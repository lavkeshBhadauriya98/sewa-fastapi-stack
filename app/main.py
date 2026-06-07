import os
import logging
from fastapi import FastAPI, HTTPException, status
from pydantic import BaseModel
from prometheus_fastapi_instrumentator import Instrumentator
import aiomysql

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger("sewa_logger")

app = FastAPI(title="Sewa Department Management API", version="2.0.0")

# Enable SRE monitoring metrics
Instrumentator().instrument(app).expose(app, endpoint="/metrics")

# A Pydantic model defines what data we expect from the user
class Department(BaseModel):
    name: str
    sewadars_count: int

async def get_db_pool():
    pwd_path = os.environ.get("DB_PASSWORD_FILE", "/run/secrets/db_root_pwd")
    with open(pwd_path, "r") as f:
        db_password = f.read().strip()

    return await aiomysql.create_pool(
        host=os.environ.get("DB_HOST", "sewa-db-tier"),
        user=os.environ.get("DB_USER", "sewa_ops"),
        password=db_password,
        db=os.environ.get("MYSQL_DATABASE", "sewa_db"),
        minsize=2,
        maxsize=10
    )

@app.on_event("startup")
async def startup_event():
    try:
        app.state.db_pool = await get_db_pool()
        logger.info("Database connection pool established successfully.")
        
        # SRE Automation: Automatically create the table if it does not exist
        async with app.state.db_pool.acquire() as conn:
            async with conn.cursor() as cur:
                await cur.execute("""
                    CREATE TABLE IF NOT EXISTS departments (
                        id INT AUTO_INCREMENT PRIMARY KEY,
                        name VARCHAR(255) NOT NULL,
                        sewadars_count INT NOT NULL
                    );
                """)
                await conn.commit()
        logger.info("Database tables verified/created successfully.")
    except Exception as e:
        logger.error(f"Database setup failed on startup: {str(e)}")

@app.get("/")
async def read_root():
    return {"status": "success", "message": "Welcome Sewadars to your FastAPI Dashboard!"}

# Endpoint 1: Fetch all departments from MySQL
@app.get("/departments")
async def get_departments():
    try:
        async with app.state.db_pool.acquire() as conn:
            async with conn.cursor(aiomysql.DictCursor) as cur:
                await cur.execute("SELECT * FROM departments;")
                result = await cur.fetchall()
                return {"status": "success", "data": result}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# Endpoint 2: Add a new department to MySQL
@app.post("/departments", status_code=status.HTTP_201_CREATED)
async def add_department(dept: Department):
    try:
        async with app.state.db_pool.acquire() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    "INSERT INTO departments (name, sewadars_count) VALUES (%s, %s);",
                    (dept.name, dept.sewadars_count)
                )
                await conn.commit()
                return {"status": "success", "message": f"Department '{dept.name}' added successfully!"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/health")
async def health_check():
    try:
        async with app.state.db_pool.acquire() as conn:
            async with conn.cursor() as cur:
                await cur.execute("SELECT 1;")
                await cur.fetchone()
        return {"status": "healthy", "database": "connected"}
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"Unhealthy: {str(e)}")
