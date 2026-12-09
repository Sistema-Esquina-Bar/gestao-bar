from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Depends
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from typing import List
from fastapi.security import OAuth2PasswordRequestForm
from schemas import Liberacao
from fastapi.middleware.cors import CORSMiddleware

from database import engine, Base, get_session
from models import Funcionario, Categoria, Produto, Pedido, PedidoProduto
from schemas import (
    FuncionarioEntrada, FuncionarioResposta,
    CategoriaEntrada, CategoriaResposta,
    ProdutoEntrada, ProdutoResposta,
    PedidoEntrada, PedidoResposta,
    PedidoProdutoEntrada, PedidoProdutoResposta
)
from security import gerar_hash_senha, conferir_senha, criar_token, usuario_atual, exigir

@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)  
    yield

app = FastAPI(title="Sistema de Gestão do Espetinho da Esquina", version="1.4", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/")
def raiz():
    return {"mensagem": "API do Espetinho da Esquina está funcionando!"}

@app.post("/cadastro", response_model=FuncionarioResposta, status_code=201)
def cadastrar(dados: FuncionarioEntrada, session: Session = Depends(get_session)):
    valores = dados.model_dump()
    valores["email"] = valores["email"].strip().lower()
    valores["senha"] = gerar_hash_senha(valores["senha"])   # NOVA
    valores["cargo"] = "garcom"                             # NOVA
    func = Funcionario(**valores, liberado=False)    
    session.add(func)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, "Email ou CPF já cadastrado")
    session.refresh(func)
    return func

@app.get("/me", response_model=FuncionarioResposta)
def meu_usuario(usuario: Funcionario = Depends(usuario_atual)):
    return usuario

@app.post("/login")
def login(form: OAuth2PasswordRequestForm = Depends(), session: Session = Depends(get_session)):
    func = session.query(Funcionario).filter_by(email=form.username.strip().lower()).first()
    if func is None or not conferir_senha(form.password, func.senha):
        raise HTTPException(401, "E-mail ou senha incorretos")
    if not func.liberado:
        raise HTTPException(403, "Aguardando liberação do gerente")
    return {"access_token": criar_token(func.id), "token_type": "bearer"}


@app.patch("/Funcionario/{id}/liberar", response_model=FuncionarioResposta,
           dependencies=[Depends(exigir("gerente"))])
def liberar(id: int, dados: Liberacao, session: Session = Depends(get_session)):
    func = session.get(Funcionario, id)
    if func is None:
        raise HTTPException(404, "Funcionário não encontrado")
    func.cargo = dados.cargo
    func.liberado = True
    session.commit()
    session.refresh(func)
    return func

@app.get("/Funcionario", response_model=List[FuncionarioResposta], dependencies=[Depends(exigir("gerente"))])
def listar_funcionarios(session: Session = Depends(get_session)):
    return session.query(Funcionario).order_by(Funcionario.nome).all()

@app.get("/Funcionario/{id}", response_model=FuncionarioResposta, dependencies=[Depends(exigir("gerente"))])
def buscar_funcionario(id: int, session: Session = Depends(get_session)):
    func = session.get(Funcionario, id)
    if func is None:
        raise HTTPException(404, "Funcionário não encontrado")
    return func

@app.delete("/Funcionario/{id}", status_code=204, dependencies=[Depends(exigir("gerente"))])
def remover_funcionario(id: int, session: Session = Depends(get_session)):
    func = session.get(Funcionario, id)
    if func is None:
        raise HTTPException(404, "Funcionário não encontrado")
    session.delete(func)  
    session.commit()

@app.post("/Categoria", response_model=CategoriaResposta, status_code=201, dependencies=[Depends(exigir("gerente"))])
def criar_categoria(dados: CategoriaEntrada, session: Session = Depends(get_session)):
    categoria_obj = Categoria(**dados.model_dump())
    session.add(categoria_obj)
    session.commit()
    session.refresh(categoria_obj)
    return categoria_obj



@app.post("/Produto", response_model=ProdutoResposta, status_code=201, dependencies=[Depends(exigir("usuario_atual"))])
def criar_produto(dados: ProdutoEntrada, session: Session = Depends(get_session)):
    prod = Produto(**dados.model_dump())
    session.add(prod)
    try:
        session.commit()
        session.refresh(prod)
    except IntegrityError:
        session.rollback()
        raise HTTPException(400, "Categoria informada inválida ou inexistente")
    return prod

@app.get("/Produto", response_model=List[ProdutoResposta])
def listar_produtos(session: Session = Depends(get_session)):
    return session.query(Produto).order_by(Produto.nome).all()

@app.get("/Produto/{id}", response_model=ProdutoResposta, dependencies=[Depends(usuario_atual)])
def buscar_produto(id: int, session: Session = Depends(get_session)):
    prod = session.get(Produto, id)
    if prod is None:
        raise HTTPException(404, "Produto não encontrado")
    return prod

@app.delete("/Produto/{id}", status_code=204, dependencies=[Depends(exigir("gerente"))])
def remover_produto(id: int, session: Session = Depends(get_session)):
    prod = session.get(Produto, id)
    if prod is None:
        raise HTTPException(404, "Produto não encontrado")
    session.delete(prod)
    session.commit()



@app.post("/Pedido", response_model=PedidoResposta, status_code=201, dependencies=[Depends(usuario_atual), Depends(exigir("garcom", "gerente"))])
def criar_pedido(dados: PedidoEntrada, session: Session = Depends(get_session)):
    pedido_obj = Pedido(**dados.model_dump())
    session.add(pedido_obj)
    try:
        session.commit()
        session.refresh(pedido_obj)
    except IntegrityError:
        session.rollback()
        raise HTTPException(400, "Funcionário informado inválido ou inexistente")
    return pedido_obj

@app.get("/Pedido", response_model=List[PedidoResposta])
def listar_pedidos(session: Session = Depends(get_session)):
    return session.query(Pedido).all()

@app.get("/Pedido/{id}", response_model=PedidoResposta, dependencies=[Depends(exigir("garcom", "gerente"))])
def buscar_pedido(id: int, session: Session = Depends(get_session)):
    pedido_obj = session.get(Pedido, id)
    if pedido_obj is None:
        raise HTTPException(404, "Pedido não encontrado")
    return pedido_obj

@app.patch("/pedidos/{id}", response_model=PedidoResposta, dependencies=[Depends(exigir("garcom", "cozinha", "gerente"))])
def atualizar_estado_pedido(id: int, novo_estado: str, session: Session = Depends(get_session)):
    pedido_obj = session.get(Pedido, id)
    if pedido_obj is None:
        raise HTTPException(404, "Pedido não encontrado")
    pedido_obj.estado_pedido = novo_estado
    session.commit()
    session.refresh(pedido_obj)
    return pedido_obj

@app.delete("/Pedido/{id}", status_code=204, dependencies=[Depends(exigir("gerente"))])
def remover_pedido(id: int, session: Session = Depends(get_session)):
    pedido_obj = session.get(Pedido, id)
    if pedido_obj is None:
        raise HTTPException(404, "Pedido não encontrado")
    session.delete(pedido_obj)
    session.commit()



@app.post("/Pedido e Produto", response_model=PedidoProdutoResposta, status_code=201, dependencies=[Depends(exigir("garcom", "gerente"))])
def criar_pedido_produto(dados: PedidoProdutoEntrada, session: Session = Depends(get_session)):
    vinc = PedidoProduto(**dados.model_dump())
    session.add(vinc)
    try:
        session.commit()
        session.refresh(vinc)
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, "Este produto já está associado a este pedido (Relação Duplicada)")
    return vinc

@app.delete("/Pedido e Produto/{id}", status_code=204, dependencies=[Depends(exigir("garcom", "gerente"))])
def remover_pedido_produto(id: int, session: Session = Depends(get_session)):
    vinc = session.get(PedidoProduto, id)
    if vinc is None:
        raise HTTPException(404, "Vínculo de Pedido/Produto não encontrado")
    session.delete(vinc)
    session.commit()