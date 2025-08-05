import os
import logging
from typing import List
from argparse import Namespace
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Body
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from ocrflux.task import TaskManager, TaskProcessor, TaskStatus
from ocrflux.dto import OCRProcessRequest, OCRResultResponse, TaskCreateResponse, TaskStatusResponse

# model_name
model = "TransGPT"
# OCR LLM service URL
url = "http://IP:PORT"
# Maximum thread count for task processor
max_workers = 4
# Task retention timeout
task_reserve_timeout=600

# Validate file types
allowed_extensions = ['.pdf', '.png', '.jpg', '.jpeg']

# Static file path
STATIC_DIR = Path(__file__).parent / "static"

# Global task manager and processor
task_manager = TaskManager()
task_processor = TaskProcessor(task_manager, max_workers=max_workers, task_reserve_timeout=task_reserve_timeout)

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifecycle management"""
    # Startup event
    logging.info("OCRFlux API service starting...")
    task_processor.start()
    logging.info("Task processor started")
    
    yield
    
    # Shutdown event
    logging.info("OCRFlux API service shutting down...")
    task_processor.stop()
    logging.info("Task processor stopped")

app = FastAPI(
    title="OCRFlux API",
    description="""
    ## OCRFlux API Service
    This is a document recognition API service based on OCRFlux model, supporting OCR processing for various document formats.
    """,
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    lifespan=lifespan
)

# Mount static files
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    """Website icon"""
    favicon_path = STATIC_DIR / "favicon-16x16.png"
    if favicon_path.exists():
        return FileResponse(str(favicon_path))
    return {"message": "No favicon"}

@app.post("/ocr/task-submit", response_model=TaskCreateResponse, tags=["Submit OCR Task"])
async def process_ocr(
    request_data: OCRProcessRequest = Body(..., description="Processing parameters")
):
    """
    Process OCR document
    
    This interface is used for OCR text recognition processing of uploaded documents.
    ### Features
    - Supports PDF, PNG, JPG, JPEG, BMP, TIFF and other formats
    - Configurable image rotation angle
    - Cross-page merge control support
    - Adjustable image processing parameters
    
    **Parameter Description:**
    - **file_path**: File path, supports local file path
    - **skip_cross_page_merge**: Whether to skip cross-page merging, default False
    - **max_page_retries**: Maximum retry count, default 1
    - **target_longest_image_dim**: Target longest image dimension, default 1024
    - **image_rotation**: Image rotation angle, supports 0, 90, 180, 270 degrees, default 0
    
    **Supported File Formats:**
    - PDF (.pdf)
    - PNG (.png)
    - JPG/JPEG (.jpg, .jpeg)
    
    **Return Results:**
    - Returns recognition results and text content on success
    - Returns error information on failure
    """
    
    file_path = request_data.file_path
    if not file_path:
        return {"error": "File path cannot be empty"}

    file_extension = os.path.splitext(file_path)[1].lower()
    
    if file_extension not in allowed_extensions:
        return {"error": f"Unsupported file type: {file_extension}. Supported types: {', '.join(allowed_extensions)}"}
    
    # Validate image rotation angle
    if request_data.image_rotation not in [0, 90, 180, 270]:
        return {"error": "Image rotation angle must be 0, 90, 180, or 270"}
    
    
    try:
        # Build parameters
        args = Namespace(
            model=model,
            skip_cross_page_merge=request_data.skip_cross_page_merge,
            max_page_retries=request_data.max_page_retries,
            url=url,
            target_longest_image_dim=request_data.target_longest_image_dim,
            image_rotation=request_data.image_rotation
        )
        
        # Create task
        task_id = task_manager.create_task(file_path, args)
        
        
        # Return task ID
        return {"task_id": task_id, "message": "Task created and added to queue"}
        
    except Exception as e:
        logging.error(f"Error occurred during processing",e)
        return {"error": f"Error occurred during processing: {str(e)}"}

@app.get("/ocr/task/{task_id}", response_model=TaskStatusResponse, tags=["OCR Task Status Query"])
async def get_task_status(task_id: str):
    """
    Get task status
    
    Get the current status of a task based on task ID.
    
    **Parameters:**
    - **task_id**: Task ID
    
    **Return Results:**
    - Task status information
    """
    task = task_manager.get_task(task_id)
    if task:
        return {
            "task_id": task.task_id,
            "file_path": task.file_path,
            "status": task.status.value,
            "error_message": task.error_message,
            "created_at": task.created_at.isoformat(),
            "started_at": task.started_at.isoformat() if task.started_at else None,
            "completed_at": task.completed_at.isoformat() if task.completed_at else None,
            # Calculate processing duration (milliseconds), only return when task has started and completed
            "duration_ms": int((task.completed_at - task.started_at).total_seconds() * 1000) if task.started_at and task.completed_at else None
        }
    else:
        return {"task_id": task_id, "file_path": "", "status": "task_not_found", "created_at":"","error_message": "Task does not exist"}


@app.get("/ocr/result/{task_id}", response_model=OCRResultResponse, tags=["Get OCR Task Result"])
async def get_task_result(task_id: str):
    """
    Get task processing result
    
    When the task is completed, get the OCR processing result.
    
    **Parameters:**
    - **task_id**: Task ID
    
    **Return Results:**
    - If task is completed, returns OCR processing result
    - If task is not completed, returns current status
    """
    task = task_manager.get_task(task_id)
    if not task:
        return OCRResultResponse(
            success=False,
            message=f"Task {task_id} does not exist",
            result=None
        )
    
    if task.status == TaskStatus.COMPLETED:
        return OCRResultResponse(
            success=True,
            message="OCR processing completed",
            result=task.result
        )
    elif task.status == TaskStatus.FAILED:
        return OCRResultResponse(
            success=False,
            message=f"OCR processing failed:{task.error_message}",
            result=None
        )
    elif task.status == TaskStatus.PROCESSING:
        return OCRResultResponse(
            success=False,
            message="Task is being processed, please query later",
            result=None
        )
    else:  # PENDING
        return OCRResultResponse(
            success=False,
            message="Task is waiting for processing, please query later",
            result=None
        )

@app.get("/health", tags=["System"])
async def health_check():
    """
    Health check interface
    
    Used to check the running status of the API service.
    
    **Return Results:**
    - status: Service status
    - service: Service name
    """
    return {"status": "200", "service": "OCRFlux API"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        app, 
        host="0.0.0.0", 
        port=18000,
        access_log=True,
        log_level="info"
    ) 