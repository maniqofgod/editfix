#!/usr/bin/env python
# run_celery_workers.py
import os
import sys
import argparse
import subprocess
import time
import platform
from multiprocessing import cpu_count

def parse_arguments():
    parser = argparse.ArgumentParser(description='Run Celery workers with different queue configurations')
    parser.add_argument('--concurrency', type=int, default=2,
                        help='Number of worker processes per worker (default: 2 - reduced for system stability)')
    parser.add_argument('--loglevel', type=str, default='INFO',
                        help='Logging level (default: INFO)')
    parser.add_argument('--worker-count', type=int, default=min(4, cpu_count()),
                        help=f'Number of worker instances to start (default: {min(4, cpu_count())} - limited to prevent system overload)')
    parser.add_argument('--pool', type=str, default=None,
                        help='Worker pool implementation (default: prefork on Unix, solo on Windows)')
    parser.add_argument('--timeout', type=int, default=10,
                        help='Timeout in seconds for worker startup (default: 10)')
    parser.add_argument('--max-tasks-per-child', type=int, default=1,
                        help='Maximum tasks per child process before restart (default: 1 for memory cleanup)')
    return parser.parse_args()

def main():
    args = parse_arguments()

    print(f"{'='*60}")
    print("VIDEO PROCESSING WORKER CONFIGURATION")
    print(f"{'='*60}")
    print(f"CPU Cores Available: {cpu_count()}")
    print(f"Workers to Start: {args.worker_count}")
    print(f"Concurrency per Worker: {args.concurrency}")
    print(f"Max Tasks per Child: {args.max_tasks_per_child}")
    print(f"Pool Type: {args.pool or ('solo' if platform.system() == 'Windows' else 'prefork')}")
    print(f"{'='*60}")

    # Initialize TTS model
    try:
        from editor_app.tts_services import initialize_tts_model
        print("Initializing TTS model for Celery workers...")
        initialize_tts_model()
        print("TTS model initialized successfully.")
    except Exception as e:
        print(f"Warning: Failed to initialize TTS model: {e}")
        print("Workers will still function but TTS features may be limited.")
    
    # Dynamically generate worker configurations for parallel processing
    worker_configs = []
    all_queues = 'cpu_intensive,user_priority_high,user_priority_normal,user_priority_low,default'

    # Create workers optimized for parallel video processing
    total_cores = cpu_count()

    # Limit concurrency to prevent system overload
    args.concurrency = min(args.concurrency, 2)
    # Limit worker count to prevent excessive resource usage
    args.worker_count = min(args.worker_count, 4)
    # If we have more workers than cores, reduce concurrency per worker
    if args.worker_count > total_cores:
        args.concurrency = max(1, args.concurrency // (args.worker_count // total_cores + 1))

    for i in range(args.worker_count):
        worker_configs.append({
            'name': f'video_worker{i+1}',
            'queues': all_queues,
            'concurrency': args.concurrency,
            'prefetch_multiplier': 1,
            'max_tasks_per_child': args.max_tasks_per_child,
        })
    
    # Start workers
    processes = []
    try:
        for config in worker_configs:
            # Determine pool implementation
            pool_arg = args.pool
            if pool_arg is None:
                # Default to solo on Windows, prefork on other systems
                pool_arg = 'solo' if platform.system() == 'Windows' else 'prefork'
            
            cmd = [
                sys.executable, '-m', 'celery', '-A', 'editor_app.celery_app', 'worker',
                '--loglevel', args.loglevel,
                '-n', f"{config['name']}@%h",
                '-Q', config['queues'],
                '--concurrency', str(config['concurrency']),
                '--prefetch-multiplier', '2',
                '--pool', pool_arg,
                '--max-tasks-per-child', str(config['max_tasks_per_child'])
            ]
            
            print(f"Starting worker: {' '.join(cmd)}")
            
            # Start the worker process - let output go directly to console
            # This avoids issues with trying to read output in a non-blocking way
            process = subprocess.Popen(cmd)
            
            # Brief pause to let process start (reduced to prevent slowdown)
            time.sleep(0.5)
            
            if process.poll() is None:  # Process is still running
                processes.append((config['name'], process))
                print(f"Started {config['name']} (PID: {process.pid})")
            else:
                print(f"Failed to start worker {config['name']} (exit code: {process.returncode})")
        
        # Wait for all processes to complete (or until interrupted)
        print(f"\n{'='*60}")
        print(f"PARALLEL VIDEO PROCESSING WORKERS STARTED")
        print(f"{'='*60}")
        print(f"Total Workers: {len(processes)}")
        print(f"Concurrency per Worker: {args.concurrency}")
        print(f"Total Processing Capacity: {len(processes) * args.concurrency} concurrent tasks")
        print(f"Queues: {all_queues}")
        print(f"{'='*60}")
        print("Workers are now ready to process video tasks in parallel!")
        print("Press Ctrl+C to stop all workers.\n")
        
        # Just monitor if processes are still running, without trying to read their output
        while processes:
            for name, process in processes[:]:
                if process.poll() is not None:
                    # Process has terminated
                    print(f"Worker {name} terminated with exit code {process.returncode}")
                    processes.remove((name, process))
            
            # Sleep to prevent CPU hogging (increased for better system responsiveness)
            time.sleep(2)
            
    except KeyboardInterrupt:
        print("\nShutting down all workers...")
        for name, process in processes:
            if process.poll() is None:  # If process is still running
                print(f"Terminating {name} (PID: {process.pid})...")
                process.terminate()
        
        # Wait for processes to terminate
        for name, process in processes:
            try:
                process.wait(timeout=5)
                print(f"Worker {name} terminated.")
            except subprocess.TimeoutExpired:
                print(f"Worker {name} did not terminate gracefully, killing...")
                process.kill()
        
        print("All workers stopped.")
    except Exception as e:
        print(f"Error running Celery workers: {e}")
        # Try to clean up any running processes
        for name, process in processes:
            if process.poll() is None:
                try:
                    process.terminate()
                    process.wait(timeout=2)
                except:
                    process.kill()
        return 1
    
    return 0

if __name__ == "__main__":
    sys.exit(main())
