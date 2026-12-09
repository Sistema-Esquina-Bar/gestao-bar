from database import Base, engine, SessionLocal
from models import Funcionario
from security import gerar_hash_senha

Base.metadata.create_all(bind=engine)

nome = input("Nome: ").strip()
email = input("E-mail: ").strip().lower()
cpf = input("CPF (11 números): ").strip()
nascimento = input("Nascimento (AAAA-MM-DD): ").strip()
senha = input("Senha (mínimo 8 caracteres, aparece na tela): ").strip()

if len(cpf) != 11 or not cpf.isdigit():
    raise SystemExit("CPF precisa ter exatamente 11 números.")
if len(senha) < 8:
    raise SystemExit("A senha precisa ter 8 caracteres ou mais.")

with SessionLocal() as s:
    s.add(Funcionario(
        nome=nome, email=email, cpf=cpf, data_nascimento=nascimento,
        senha=gerar_hash_senha(senha), cargo="gerente", liberado=True))
    s.commit()
print("Gerente criado com sucesso.")