module.exports = {
  apps : [{
    name   : "flask-app",
    script : "run.py",
    interpreter : "e:/editfix/venv/Scripts/python.exe",
    cwd    : "e:/editfix",
    env: {
      "FLASK_APP": "editor_app",
      "FLASK_ENV": "development",
      "PATH": "C:\\Program Files\\Python311;C:\\Program Files\\Python311\\Scripts;" + process.env.PATH,
      "PYTHONPATH": "e:/editfix"
    },
    windowsHide: true,
    watch: false,
    ignore_watch: ["node_modules", "instance", "logs"],
    log_file: "flask_pm2.log",
    error_file: "flask_pm2.error.log",
    out_file: "flask_pm2.out.log"
  }, {
    name   : "celery-workers",
    script : "run_celery_workers.py",
    interpreter : "e:/editfix/venv/Scripts/python.exe",
    cwd    : "e:/editfix",
    env: {
      "PATH": "C:\\Program Files\\Python311;C:\\Program Files\\Python311\\Scripts;" + process.env.PATH,
      "PYTHONPATH": "e:/editfix"
    },
    windowsHide: true,
    watch: false,
    ignore_watch: ["node_modules", "instance", "logs"],
    log_file: "celery_pm2.log",
    error_file: "celery_pm2.error.log",
    out_file: "celery_pm2.out.log"
  }]
};