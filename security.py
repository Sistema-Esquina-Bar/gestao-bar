import hashlib
import hmac
import os
import unicodedata
from datetime import datetime, timedelta, timezone

import jwt
from dotenv import load_dotenv
from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from database import get_session
from models import Funcionario

load_dotenv()
SECRET_KEY = os.getenv("SECRET_KEY")
if not SECRET_KEY or len(SECRET_KEY) < 32:
    raise RuntimeError("Defina SECRET_KEY no .env com 32 caracteres ou mais "
                       "(python -c \"import secrets; print(secrets.token_hex(32))\")")
oauth2 = OAuth2PasswordBearer(tokenUrl="login")


def gerar_hash_senha(senha: str) -> str:
    sal = os.urandom(16)
    h = hashlib.scrypt(senha.encode(), salt=sal, n=2**14, r=8, p=1)
    return sal.hex() + ":" + h.hex()


def conferir_senha(senha: str, guardado: str) -> bool:
    sal, esperado = guardado.split(":")
    h = hashlib.scrypt(senha.encode(), salt=bytes.fromhex(sal), n=2**14, r=8, p=1)
    return hmac.compare_digest(h.hex(), esperado)


def criar_token(id: int) -> str:
    exp = datetime.now(timezone.utc) + timedelta(hours=8)
    return jwt.encode({"sub": str(id), "exp": exp}, SECRET_KEY, algorithm="HS256")


def usuario_atual(token: str = Depends(oauth2), session: Session = Depends(get_session)):
    try:
        dados = jwt.decode(token, SECRET_KEY, algorithms=["HS256"])
        id = int(dados["sub"])
    except (jwt.InvalidTokenError, KeyError, ValueError):
        raise HTTPException(401, "Sessão inválida ou expirada")
    usuario = session.get(Funcionario, id)
    if usuario is None or not usuario.liberado:
        raise HTTPException(401, "Acesso não liberado")
    return usuario


def normalizar_cargo(cargo: str) -> str:
    """'Garçom ', 'garçom' e 'garcom' viram todos 'garcom'."""
    sem_acento = unicodedata.normalize("NFKD", cargo or "").encode("ascii", "ignore").decode()
    return sem_acento.strip().lower()


def tem_cargo(usuario: Funcionario, *cargos: str) -> bool:
    return normalizar_cargo(usuario.cargo) in {normalizar_cargo(c) for c in cargos}


def exigir(*cargos: str):
    def verificar(usuario: Funcionario = Depends(usuario_atual)):
        if not tem_cargo(usuario, *cargos):
            raise HTTPException(403, f"Sem permissão para esta ação (seu cargo: {usuario.cargo}).")
        return usuario
    return verificar
