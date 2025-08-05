from typing import Optional, List
from pydantic import BaseModel, Field

class OCRProcessRequest(BaseModel):
    """OCR processing request model"""
    file_path: str = Field(
        ..., 
        description="File path, supports local file path",
        example="/path/to/document.pdf"
    )
    skip_cross_page_merge: bool = Field(
        default=False, 
        description="Whether to skip cross-page merging, default False"
    )
    max_page_retries: int = Field(
        default=1, 
        description="Maximum retry count, default 1",
        ge=1,
        le=5
    )
    target_longest_image_dim: Optional[int] = Field(
        default=1024, 
        description="Target longest image dimension, default 1024",
        ge=512,
        le=2048
    )
    image_rotation: Optional[int] = Field(
        default=0, 
        description="Image rotation angle, supports 0, 90, 180, 270 degrees, default 0",
        example=0
    )
    
    class Config:
        json_schema_extra = {
            "example": {
                "file_path": "/path/to/document.pdf",
                "skip_cross_page_merge": False,
                "max_page_retries": 1,
                "target_longest_image_dim": 1024,
                "image_rotation": 0
            }
        }

class OCRResultResponse(BaseModel):
    """OCR processing response model"""
    success: bool = Field(description="Whether processing was successful")
    message: str = Field(description="Processing result message")
    result: Optional[dict] = Field(
        default=None, 
        description="OCR recognition result data, contains text content and layout information"
    )
    
    class Config:
        json_schema_extra = {
            "example": {
                "success": True,
                "message": "OCR processing successful",
                "data": {
                    "text": "Recognized text content...",
                    "pages": [
                        {
                            "page_number": 1,
                            "text": "Page 1 text content...",
                            "layout": "Text layout information..."
                        }
                    ]
                }
            }
        }

class TaskCreateResponse(BaseModel):
    """Task creation response model"""
    task_id: str = Field(description="Task ID")
    message: str = Field(description="Task creation message")
    
    class Config:
        json_schema_extra = {
            "example": {
                "task_id": "550e8400-e29b-41d4-a716-446655440000",
                "message": "Task created and added to queue"
            }
        }

class TaskStatusResponse(BaseModel):
    """Task status response model"""
    task_id: str = Field(description="Task ID")
    file_path: str = Field(description="File path")
    status: str = Field(description="Task status")
    result: Optional[dict] = Field(default=None, description="Processing result")
    error_message: Optional[str] = Field(default=None, description="Error message")
    created_at: str = Field(description="Creation time")
    started_at: Optional[str] = Field(default=None, description="Start time")
    completed_at: Optional[str] = Field(default=None, description="Completion time")
    duration_ms: Optional[int] = Field(default=None, description="Processing duration in milliseconds")
    
    class Config:
        json_schema_extra = {
            "example": {
                "task_id": "550e8400-e29b-41d4-a716-446655440000",
                "file_path": "/path/to/document.pdf",
                "status": "processing",
                "result": None,
                "error_message": None,
                "created_at": "2024-01-01T12:00:00",
                "started_at": "2024-01-01T12:00:05",
                "completed_at": None,
                "duration_ms": 5000
            }
        }
