"""Run the Windows presentation demo with its own local MySQL schema."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

import httpx
import pymysql
import uvicorn

from seed_demo import main as seed


ROOT = Path(__file__).resolve().parents[1]
DB_DIR = ROOT / "oros-demo-db"


def create_schema(process, port):
    for attempt in range(15):
        if process.poll() is not None:
            raise RuntimeError(f"MySQL exited during startup. Check {DB_DIR / 'server.log'}.")
        try:
            connection = pymysql.connect(host="127.0.0.1", port=port, user="root", connect_timeout=1)
            break
        except pymysql.MySQLError:
            if attempt == 14:
                raise
            time.sleep(.5)
    with connection:
        with connection.cursor() as cursor:
            cursor.execute("CREATE DATABASE IF NOT EXISTS oros_demo")


def run(mysql, port, verify):
    args = [str(mysql), "--no-defaults", f"--datadir={DB_DIR}", "--console"]
    if not (DB_DIR / "mysql").is_dir():
        subprocess.run(args + ["--initialize-insecure"], check=True)
    with (DB_DIR / "server.log").open("a", encoding="utf-8") as log:
        mysql_process = subprocess.Popen(
            args + [f"--port={port}", "--bind-address=127.0.0.1", "--mysqlx=OFF"],
            stdout=log,
            stderr=log,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        api = None
        worker = None
        try:
            create_schema(mysql_process, port)
            os.environ.update(OROS_DB_HOST="127.0.0.1", OROS_DB_PORT=str(port),
                              OROS_DB_NAME="oros_demo", OROS_DB_USER="root",
                              OROS_DB_PASSWORD="")
            sys.path.insert(0, str(ROOT))
            from api.main import app

            api = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=8000, log_level="warning"))
            worker = threading.Thread(target=api.run, daemon=True)
            worker.start()
            for attempt in range(50):
                if api.started:
                    break
                if not worker.is_alive():
                    raise RuntimeError("The API exited during startup.")
                time.sleep(.1)
            with httpx.Client(base_url="http://127.0.0.1:8000", timeout=5) as client:
                client.get("/docs").raise_for_status()
                menu = client.get("/menu/")
                menu.raise_for_status()
                if not menu.json():
                    seed()
            if verify:
                print("Swagger and MySQL demo data are ready.")
            else:
                print("Open http://127.0.0.1:8000/docs.")
                input("Press Enter to stop the demo. ")
        finally:
            if api is not None:
                api.should_exit = True
            if worker is not None:
                worker.join(timeout=5)
            if mysql_process.poll() is None:
                admin = mysql.with_name("mysqladmin.exe")
                subprocess.run([str(admin), "--protocol=TCP", "-h", "127.0.0.1",
                                "-P", str(port), "-u", "root", "shutdown"],
                               check=False, timeout=10)
                if mysql_process.poll() is None:
                    mysql_process.terminate()
                mysql_process.wait(timeout=10)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mysql", type=Path)
    parser.add_argument("port", type=int)
    parser.add_argument("--verify", action="store_true")
    options = parser.parse_args()
    run(options.mysql, options.port, options.verify)
