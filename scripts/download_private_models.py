"""Descarga privada de los modelos verificados de Los Linos."""
import hashlib
import json
import os
import tempfile
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent.parent
ARTIFACTS = ROOT / "artifacts"
MANIFEST = ARTIFACTS / "model_sha256.json"

PROJECT = "peyxsndanykxqedqwzky"
BUCKET = "modelos-privados-los-linos"

REQUIRED = {
    "preprocesador_OE1.joblib",
    "modelo_stacking_shap_los_linos_v1.joblib",
}


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(262144), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main():
    key = os.environ.get("SUPABASE_SECRET_KEY", "").strip()

    if not key.startswith("sb_secret_"):
        raise SystemExit(
            "Falta SUPABASE_SECRET_KEY en el entorno."
        )

    expected = json.loads(
        MANIFEST.read_text(encoding="utf-8-sig")
    )

    if set(expected) != REQUIRED:
        raise SystemExit("Manifiesto de modelos incorrecto.")

    ARTIFACTS.mkdir(parents=True, exist_ok=True)

    for name in sorted(REQUIRED):
        digest = expected[name]

        if (
            not isinstance(digest, str)
            or len(digest) != 64
            or any(c not in "0123456789abcdef" for c in digest)
        ):
            raise SystemExit("Hash de modelo invalido.")

        target = ARTIFACTS / name

        if target.is_file() and sha256_file(target) == digest:
            print(f"Modelo verificado: {name}", flush=True)
            continue

        url = (
            f"https://{PROJECT}.supabase.co"
            f"/storage/v1/object/authenticated/{BUCKET}/{name}"
        )

        request = Request(
            url,
            headers={
                "apikey": key,
                "Accept": "application/octet-stream",
            },
        )

        temporary = None

        try:
            with urlopen(request, timeout=45) as response:
                with tempfile.NamedTemporaryFile(
                    mode="wb",
                    dir=ARTIFACTS,
                    prefix=".modelo_",
                    suffix=".part",
                    delete=False,
                ) as output:
                    temporary = Path(output.name)

                    while True:
                        chunk = response.read(262144)
                        if not chunk:
                            break
                        output.write(chunk)

            if sha256_file(temporary) != digest:
                raise RuntimeError(
                    f"Integridad SHA256 incorrecta: {name}"
                )

            os.replace(temporary, target)
            print(f"Modelo descargado y verificado: {name}", flush=True)

        except HTTPError as error:
            raise SystemExit(
                f"Descarga fallida de {name}: HTTP {error.code}"
            ) from None

        except URLError:
            raise SystemExit(
                f"Error de red al descargar {name}"
            ) from None

        finally:
            if temporary is not None and temporary.exists():
                temporary.unlink()

    print("MODELOS LISTOS: 2 de 2", flush=True)


if __name__ == "__main__":
    main()