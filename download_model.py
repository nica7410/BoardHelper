"""다국어 E5 모델의 고정된 두 파일만 내려받고 SHA-256을 검증한다."""
import hashlib
from pathlib import Path
from urllib.request import urlopen

MODEL_DIR = Path(__file__).parent / ".models"
REVISION = "761b726dd34fb83930e26aab4e9ac3899aa1fa78"
FILES = {
    "tokenizer.json": "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
    "onnx/model_quantized.onnx": "f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193",
}


def digest(path):
    checksum = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            checksum.update(block)
    return checksum.hexdigest()


def download():
    MODEL_DIR.mkdir(exist_ok=True)
    for name, expected in FILES.items():
        path = MODEL_DIR / Path(name).name
        if path.exists() and digest(path) == expected:
            continue
        print("Downloading", name, flush=True)
        url = f"https://huggingface.co/Xenova/multilingual-e5-small/resolve/{REVISION}/{name}"
        temp = path.with_suffix(".part")
        with urlopen(url, timeout=90) as response, temp.open("wb") as file:
            for block in iter(lambda: response.read(1024 * 1024), b""):
                file.write(block)
        if digest(temp) != expected:
            raise ValueError(f"{name} checksum mismatch")
        temp.replace(path)


if __name__ == "__main__":
    download()
