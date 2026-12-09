from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import os
from dotenv import load_dotenv
from fastapi import Depends, Header, HTTPException
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session
import jwt

from database import get_session
from models import Funcionario

load_dotenv()
SECRET_KEY = os.getenv("SECRET_KEY")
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
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Token inválido ou expirado")
    usuario = session.get(Funcionario, int(dados["sub"]))
    if usuario is None or not usuario.liberado:
        raise HTTPException(401, "Acesso não liberado")
    return usuario

def exigir(*cargos: str):
    def verificar(usuario: Funcionario = Depends(usuario_atual)):
        if usuario.cargo not in cargos:
            raise HTTPException(403, "Sem permissão")
        return usuario
    return verificar

