import os

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

app = FastAPI()

app.mount(
    "/",
    StaticFiles(directory=os.path.join(BASE_DIR, "miniapp"), html=True),
    name="miniapp",
)