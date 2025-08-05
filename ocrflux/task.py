import uuid
import asyncio
import threading
import logging
import os
import requests
from typing import Optional, Dict, List
from argparse import Namespace
from enum import Enum
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from pathlib import Path
from urllib.parse import urlparse
from ocrflux.client import request

TEMP_DIR = Path(__file__).parent /"temp"

# Task status enumeration
class TaskStatus(Enum):
    PENDING = "pending"      # Waiting for processing
    PROCESSING = "processing"  # Currently processing
    COMPLETED = "completed"    # Processing completed
    FAILED = "failed"         # Processing failed

@dataclass
class Task:
    """Task class"""
    task_id: str
    file_path: str
    args: Namespace
    status: TaskStatus = TaskStatus.PENDING
    result: Optional[dict] = None
    error_message: Optional[str] = None
    created_at: datetime = field(default_factory=datetime.now)
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    
    def to_dict(self) -> dict:
        """Convert to dictionary format"""
        return {
            "task_id": self.task_id,
            "file_path": self.file_path,
            "status": self.status.value,
            "result": self.result,
            "error_message": self.error_message,
            "created_at": self.created_at.isoformat(),
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None
        }

class TaskManager:
    """Global task manager"""
    def __init__(self):
        self.tasks: Dict[str, Task] = {}
        self.lock = threading.Lock()
    
    def create_task(self, file_path: str, args: Namespace) -> str:
        """Create new task"""
        task_id = str(uuid.uuid4())
        task = Task(task_id=task_id, file_path=file_path, args=args)
        
        with self.lock:
            self.tasks[task_id] = task
        
        logging.info(f"Created new task: {task_id}, file: {file_path}")
        return task_id
    
    def get_task(self, task_id: str) -> Optional[Task]:
        """Get task"""
        with self.lock:
            task = self.tasks.get(task_id)
            return task
    
    def update_task_status(self, task_id: str, status: TaskStatus, result: Optional[dict] = None, error_message: Optional[str] = None):
        """Update task status"""
        with self.lock:
            if task_id in self.tasks:
                task = self.tasks[task_id]
                task.status = status
                if status == TaskStatus.PROCESSING:
                    task.started_at = datetime.now()
                elif status in [TaskStatus.COMPLETED, TaskStatus.FAILED]:
                    task.completed_at = datetime.now()
                
                if result is not None:
                    task.result = result
                if error_message is not None:
                    task.error_message = error_message
                
                logging.info(f"Task {task_id} status updated to: {status.value}")
    
    def get_pending_tasks(self) -> List[Task]:
        """Get pending task list"""
        with self.lock:
            return [task for task in self.tasks.values() if task.status == TaskStatus.PENDING]
    
    def get_all_tasks(self) -> List[Task]:
        """Get all tasks"""
        with self.lock:
            return list(self.tasks.values())

class TaskProcessor:
    """Task processor"""
    def __init__(self, task_manager: TaskManager, max_workers: int = 4, task_reserve_timeout:int=600):
        self.task_manager = task_manager
        self.executor = ThreadPoolExecutor(max_workers=max_workers)
        self.running = False
        self.task_submit_thread = None
        self.task_reserve_thread = None
        self.task_reserve_timeout = task_reserve_timeout

    def start(self):
        """Start task processor"""
        if not self.running:
            self.running = True
            self.task_submit_thread = threading.Thread(target=self._worker_loop,daemon=True)
            self.task_submit_thread.start()
            logging.info("Task processor started")
            
            self.task_reserve_thread = threading.Thread(target=self._reserve_tasks, args=(self.task_reserve_timeout,), daemon=True)
            self.task_reserve_thread.start()
            logging.info("Task retention thread started")
                    
    
    def stop(self):
        """Stop task processor"""
        self.running = False
        if self.task_submit_thread:
            self.task_submit_thread.join()
        if self.task_reserve_thread:
            self.task_reserve_thread.join()
        self.executor.shutdown(wait=True)
        logging.info("Task processor stopped")
    
    def _worker_loop(self):
        """Worker loop"""
        while self.running:
            try:
                pending_tasks = self.task_manager.get_pending_tasks()
                if pending_tasks:
                    # Get the first pending task
                    task = pending_tasks[0]
                    self.task_manager.update_task_status(task.task_id, TaskStatus.PROCESSING)
                    
                    # Submit to thread pool for execution
                    future = self.executor.submit(self._process_task, task)
                    future.add_done_callback(lambda f, task_id=task.task_id: self._task_completed(f, task_id))
                
                # Brief sleep to avoid high CPU usage
                threading.Event().wait(2)
                
            except Exception as e:
                logging.error(f"Error occurred in worker loop: {e}")
                threading.Event().wait(1.0)
    
    def _process_task(self, task: Task):
        """Process single task"""
        try:
            logging.info(f"Starting to process task:{task.task_id}")
            
            # Run async function in new event loop
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            
            try:
                # Check if it's a URL
                is_url = task.file_path.startswith(('http://', 'https://'))
                local_file_path = task.file_path
                temp_file_path = None
                
                if is_url:
                    try:
                        local_file_path = loop.run_until_complete(_download_file_from_url(task.file_path))
                        temp_file_path = local_file_path
                        logging.info(f"File downloaded to local:{local_file_path}")
                    except Exception as e:
                        logging.error(f"Failed to download file to local:{task.file_path}")
                        raise e
        
                result = loop.run_until_complete(request(task.args, local_file_path))
                
                if result is not None:
                    self.task_manager.update_task_status(task.task_id, TaskStatus.COMPLETED, result=result)
                    logging.info(f"Task {task.task_id} processing completed")
                else:
                    self.task_manager.update_task_status(
                        task.task_id, 
                        TaskStatus.FAILED, 
                        error_message="OCR processing returned empty result"
                    )
                    logging.error(f"Task {task.task_id} processing failed: returned empty result")
                    
            except Exception as e:
                logging.error(f"Task {task.task_id} processing failed: {str(e)}")
                error_msg = f"Error occurred during processing:{str(e)}"
                self.task_manager.update_task_status(task.task_id, TaskStatus.FAILED, error_message=error_msg)
            finally:
                if temp_file_path and os.path.exists(temp_file_path):
                    try:
                        os.remove(temp_file_path)
                        logging.info(f"Local temporary file deleted:{temp_file_path}")
                    except Exception as cleanup_e:
                        logging.error(f"Failed to delete local temporary file:{temp_file_path}, error:{str(cleanup_e)}")
                loop.close()
                
        except Exception as e:
            error_msg = f"Task processing exception: {str(e)}"
            self.task_manager.update_task_status(task.task_id, TaskStatus.FAILED, error_message=error_msg)
            

    
    def _task_completed(self, future, task_id: str):
        """Task completion callback"""
        try:
            future.result()  # Get result, will throw exception if there is one
        except Exception as e:
            logging.error(f"Task {task_id} execution exception: {e}") 
            
    
    def _reserve_tasks(self,task_reserve_timeout:int=600):
        """Delete tasks with status older than specified minutes"""
        while self.running:
            now = datetime.now()
            to_delete = []
            for task_id, task in self.task_manager.tasks.items():
                if task.completed_at:
                    if (now - task.completed_at).total_seconds() > task_reserve_timeout:
                        to_delete.append(task_id)
            for task_id in to_delete:
                del self.task_manager.tasks[task_id]
                logging.info(f"Expired task cleaned: {task_id}")
            
            threading.Event().wait(60)
        
        
async def _download_file_from_url(url: str) -> str:
    """Download file from URL to temporary directory"""
    try:
        response = requests.get(url, stream=True)
        response.raise_for_status()
        
        # Extract filename from URL
        parsed_url = urlparse(url)
        filename = os.path.basename(parsed_url.path)
        if not filename or '.' not in filename:
            filename = "downloaded_file.pdf"
        # Add timestamp to filename
        import time
        timestamp = time.strftime("%Y%m%d%H%M%S")
        name, ext = os.path.splitext(filename)
        filename = f"{name}_{timestamp}{ext}"
        
        # Create temporary folder (if it doesn't exist)
        if not TEMP_DIR.exists():
            TEMP_DIR.mkdir(parents=True, exist_ok=True)
        
        temp_file_path = os.path.join(TEMP_DIR, filename)
        
        with open(temp_file_path, 'wb') as f:
            for chunk in response.iter_content(chunk_size=8192):
                f.write(chunk)
        
        return temp_file_path
    except Exception as e:
        logging.error(f"Failed to download file:{url}, error:{str(e)}")
        raise e