# editor_app/task_router.py
import logging
from .models import User, Job
from .extensions import db

class UserTaskRouter:
    """
    Handles dynamic routing of tasks based on user priority and system load.
    This ensures that multiple users can process tasks concurrently without
    blocking each other.
    """
    
    @staticmethod
    def get_queue_for_task(task_name, user_id=None, priority=None):
        """
        Determines the appropriate queue for a task based on user and priority.
        
        Args:
            task_name (str): The name of the task being routed
            user_id (int, optional): The ID of the user submitting the task
            priority (str, optional): Priority level ('high', 'normal', 'low')
            
        Returns:
            dict: Queue routing information
        """
        # Default routing for non-video processing tasks
        if task_name != 'editor_app.tasks.process_video_task':
            return {'queue': 'default'}
            
        # For video processing tasks, use priority-based routing
        if not priority:
            priority = 'normal'
            
        # Map priority to queue
        priority_queue_map = {
            'high': 'user_priority_high',
            'normal': 'user_priority_normal',
            'low': 'user_priority_low'
        }
        
        queue = priority_queue_map.get(priority, 'user_priority_normal')
        routing_key = f"user.{priority}"
        
        return {
            'queue': queue,
            'routing_key': routing_key
        }
    
    @staticmethod
    def apply_task_options(task, user_id=None, priority=None):
        """
        Applies routing options to a task before it's sent to Celery.
        
        Args:
            task: The Celery task to be configured
            user_id (int, optional): The ID of the user submitting the task
            priority (str, optional): Priority level ('high', 'normal', 'low')
            
        Returns:
            task: The configured task with routing options applied
        """
        routing = UserTaskRouter.get_queue_for_task(
            task.name, user_id=user_id, priority=priority
        )
        
        # Apply routing options
        task_options = {
            'queue': routing['queue']
        }
        
        if 'routing_key' in routing:
            task_options['routing_key'] = routing['routing_key']
            
        # Apply user-specific rate limits if needed
        if user_id:
            try:
                # Get active job count for this user
                active_jobs = Job.query.filter_by(
                    user_id=user_id,
                    status='STARTED'
                ).count()
                
                # If user has many active jobs, add a small delay
                if active_jobs > 2:
                    task_options['countdown'] = 5 * (active_jobs - 2)
            except Exception as e:
                logging.error(f"Error checking user job count: {e}")
                
        return task_options