import os
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import List

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

import schemas as s
from database import Base, engine, get_session
from models import (Categoria, Fechamento, Funcionario, ItemPedido, Pedido,
                    Produto, Venda, agora)
from security import (conferir_senha, criar_token, exigir, gerar_hash_senha, tem_cargo,
                      usuario_atual)

FUSO = timezone(timedelta(hours=int(os.getenv("FUSO_HORAS", "-3"))))  # Brasília = -3
ORIGENS = [o.strip().rstrip("/") for o in
           os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()]


def migrar_banco():
    """Atualiza um banco antigo (create_all não adiciona colunas em tabelas que já existem)."""
    falso = "FALSE" if engine.dialect.name == "postgresql" else "0"
    insp = inspect(engine)
    colunas = lambda tabela: {c["name"] for c in insp.get_columns(tabela)}
    with engine.begin() as con:
        cat = colunas("categoria")
        if "cozinha" not in cat:
            con.execute(text(f"ALTER TABLE categoria ADD COLUMN cozinha BOOLEAN NOT NULL DEFAULT {falso}"))
        if "setor" not in cat:
            con.execute(text("ALTER TABLE categoria ADD COLUMN setor VARCHAR NOT NULL DEFAULT 'balcao'"))
            con.execute(text("UPDATE categoria SET setor = 'cozinha' WHERE cozinha IS TRUE"))
            con.execute(text("UPDATE categoria SET setor = 'espetinho' WHERE lower(categoria) LIKE '%espet%'"))
            con.execute(text("UPDATE categoria SET cozinha = TRUE WHERE setor != 'balcao'"))
        item = colunas("item_pedido")
        if "cozinha" not in item:
            con.execute(text(f"ALTER TABLE item_pedido ADD COLUMN cozinha BOOLEAN NOT NULL DEFAULT {falso}"))
        if "setor" not in item:
            con.execute(text("ALTER TABLE item_pedido ADD COLUMN setor VARCHAR NOT NULL DEFAULT 'balcao'"))
            con.execute(text(
                "UPDATE item_pedido SET setor = COALESCE((SELECT c.setor FROM produto p "
                "JOIN categoria c ON c.id = p.categoria_id WHERE p.id = item_pedido.produto_id), 'cozinha') "
                "WHERE cozinha IS TRUE"))


def criar_gerente_inicial():
    """Em produção não há terminal para rodar criar_gerente.py: o primeiro gerente vem do ambiente."""
    email = os.getenv("GERENTE_EMAIL", "").strip().lower()
    senha = os.getenv("GERENTE_SENHA", "")
    if not email or not senha:
        return
    from database import SessionLocal
    with SessionLocal() as session:
        if session.query(Funcionario).filter_by(cargo="gerente").first():
            return  # já existe um gerente; as variáveis são ignoradas
        session.add(Funcionario(
            email=email, nome=os.getenv("GERENTE_NOME", "Gerente").strip(),
            cpf=os.getenv("GERENTE_CPF", "00000000000").strip(),
            data_nascimento=os.getenv("GERENTE_NASCIMENTO", "2000-01-01").strip(),
            senha=gerar_hash_senha(senha), cargo="gerente", liberado=True))
        session.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    migrar_banco()
    criar_gerente_inicial()
    yield

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "https://gestao-bar-front-end.vercel.app",  # sem barra no final
    ],
    allow_methods=["*"],
    allow_headers=["*"],  # precisa liberar o header X-API-Key
)

app = FastAPI(title="Sistema de Gestão do Espetinho da Esquina", version="2.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=ORIGENS, allow_methods=["*"], allow_headers=["*"])

GERENTE = Depends(exigir("gerente"))
SALAO = Depends(exigir("garcom", "gerente"))
LOGADO = Depends(usuario_atual)


# ---------- apoio ----------
def inicio_do_dia() -> datetime:
    local = datetime.now(FUSO).replace(hour=0, minute=0, second=0, microsecond=0)
    return local.astimezone(timezone.utc).replace(tzinfo=None)


def buscar(session: Session, modelo, id: int, mensagem: str):
    obj = session.get(modelo, id)
    if obj is None:
        raise HTTPException(404, mensagem)
    return obj


def comanda_aberta(session: Session, id: int) -> Pedido:
    pedido = buscar(session, Pedido, id, "Comanda não encontrada")
    if pedido.estado != "aberto":
        raise HTTPException(409, "Esta comanda não está aberta")
    return pedido


def cancelar_item(item: ItemPedido):
    if item.status == "cancelado":
        return
    # volta ao estoque o que ainda não foi feito (fila) ou o que não passa pela cozinha e não foi entregue
    if item.status == "fila" or (item.status == "pronto" and not item.cozinha):
        item.produto.estoque += 1
    item.status = "cancelado"


# de qual status o item vem, e quem pode fazer a mudança
TRANSICOES = {
    "preparando": ("fila", {"cozinha", "gerente"}),
    "pronto": ("preparando", {"cozinha", "gerente"}),
    "entregue": ("pronto", {"garcom", "gerente"}),
}


def aplicar_status(item: ItemPedido, status: str):
    item.status = status
    if status == "preparando":
        item.iniciou_em = agora()
    elif status == "pronto":
        item.pronto_em = agora()


# ---------- acesso ----------
@app.get("/")
def raiz():
    return {"mensagem": "API do Espetinho da Esquina está funcionando!"}


@app.post("/cadastro", response_model=s.FuncionarioResposta, status_code=201)
def cadastrar(dados: s.FuncionarioEntrada, session: Session = Depends(get_session)):
    func = Funcionario(
        email=dados.email.strip().lower(), nome=dados.nome.strip(), cpf=dados.cpf,
        data_nascimento=dados.data_nascimento.isoformat(),
        senha=gerar_hash_senha(dados.senha),
        cargo="garcom", liberado=False,  # o gerente define o cargo e libera
    )
    session.add(func)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, "E-mail ou CPF já cadastrado")
    session.refresh(func)
    return func


@app.post("/login")
def login(form: OAuth2PasswordRequestForm = Depends(), session: Session = Depends(get_session)):
    func = session.query(Funcionario).filter_by(email=form.username.strip().lower()).first()
    if func is None or not conferir_senha(form.password, func.senha):
        raise HTTPException(401, "E-mail ou senha incorretos")
    if not func.liberado:
        raise HTTPException(403, "Aguardando liberação do gerente")
    return {"access_token": criar_token(func.id), "token_type": "bearer"}


@app.get("/me", response_model=s.FuncionarioResposta)
def meu_usuario(usuario: Funcionario = LOGADO):
    return usuario


@app.get("/garcons", response_model=List[s.Garcom], dependencies=[LOGADO])
def listar_garcons(session: Session = Depends(get_session)):
    return (session.query(Funcionario)
            .filter(Funcionario.liberado.is_(True), Funcionario.cargo.in_(["garcom", "gerente"]))
            .order_by(Funcionario.nome).all())


# ---------- funcionários (gerente) ----------
@app.get("/Funcionario", response_model=List[s.FuncionarioResposta], dependencies=[GERENTE])
def listar_funcionarios(session: Session = Depends(get_session)):
    return session.query(Funcionario).order_by(Funcionario.nome).all()


@app.patch("/Funcionario/{id}/liberar", response_model=s.FuncionarioResposta)
def liberar(id: int, dados: s.Liberacao, usuario: Funcionario = GERENTE,
            session: Session = Depends(get_session)):
    func = buscar(session, Funcionario, id, "Funcionário não encontrado")
    if func.id == usuario.id:
        raise HTTPException(400, "Você não pode alterar o seu próprio cargo")
    func.cargo = dados.cargo
    func.liberado = True
    session.commit()
    session.refresh(func)
    return func


@app.delete("/Funcionario/{id}", status_code=204)
def remover_funcionario(id: int, usuario: Funcionario = GERENTE,
                        session: Session = Depends(get_session)):
    func = buscar(session, Funcionario, id, "Funcionário não encontrado")
    if func.id == usuario.id:
        raise HTTPException(400, "Você não pode remover a si mesmo")
    session.delete(func)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, "Este funcionário tem comandas registradas e não pode ser removido")


# ---------- categorias e produtos ----------
@app.get("/Categoria", response_model=List[s.CategoriaResposta], dependencies=[LOGADO])
def listar_categorias(session: Session = Depends(get_session)):
    return session.query(Categoria).order_by(Categoria.id).all()


@app.post("/Categoria", response_model=s.CategoriaResposta, status_code=201, dependencies=[GERENTE])
def criar_categoria(dados: s.CategoriaEntrada, session: Session = Depends(get_session)):
    categoria = Categoria(categoria=dados.categoria.strip(), setor=dados.setor,
                          cozinha=dados.setor != "balcao")
    session.add(categoria)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, "Já existe uma categoria com esse nome")
    session.refresh(categoria)
    return categoria


@app.patch("/Categoria/{id}", response_model=s.CategoriaResposta, dependencies=[GERENTE])
def editar_categoria(id: int, dados: s.CategoriaEdicao, session: Session = Depends(get_session)):
    categoria = buscar(session, Categoria, id, "Categoria não encontrada")
    if dados.categoria is not None:
        categoria.categoria = dados.categoria.strip()
    if dados.setor is not None:  # vale para os próximos pedidos; os já enviados não mudam
        categoria.setor = dados.setor
        categoria.cozinha = dados.setor != "balcao"
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, "Já existe uma categoria com esse nome")
    session.refresh(categoria)
    return categoria


@app.get("/Produto", response_model=List[s.ProdutoResposta], dependencies=[LOGADO])
def listar_produtos(session: Session = Depends(get_session)):
    return session.query(Produto).filter(Produto.ativo.is_(True)).order_by(Produto.nome).all()


def buscar_categoria(session: Session, id: int):
    if session.get(Categoria, id) is None:
        raise HTTPException(400, "Categoria inexistente")


@app.post("/Produto", response_model=s.ProdutoResposta, status_code=201, dependencies=[GERENTE])
def criar_produto(dados: s.ProdutoEntrada, session: Session = Depends(get_session)):
    buscar_categoria(session, dados.categoria_id)
    produto = Produto(**dados.model_dump())
    session.add(produto)
    session.commit()
    session.refresh(produto)
    return produto


@app.patch("/Produto/{id}", response_model=s.ProdutoResposta, dependencies=[GERENTE])
def editar_produto(id: int, dados: s.ProdutoEdicao, session: Session = Depends(get_session)):
    produto = buscar(session, Produto, id, "Produto não encontrado")
    mudancas = dados.model_dump(exclude_unset=True, exclude_none=True)
    if "categoria_id" in mudancas:
        buscar_categoria(session, mudancas["categoria_id"])
    for campo, valor in mudancas.items():
        setattr(produto, campo, valor)
    session.commit()
    session.refresh(produto)
    return produto


@app.post("/Produto/{id}/estoque", response_model=s.ProdutoResposta, dependencies=[GERENTE])
def entrada_de_estoque(id: int, dados: s.EntradaEstoque, session: Session = Depends(get_session)):
    produto = buscar(session, Produto, id, "Produto não encontrado")
    produto.estoque += dados.quantidade
    session.commit()
    session.refresh(produto)
    return produto


@app.delete("/Produto/{id}", status_code=204, dependencies=[GERENTE])
def remover_produto(id: int, session: Session = Depends(get_session)):
    produto = buscar(session, Produto, id, "Produto não encontrado")
    produto.ativo = False  # as vendas antigas continuam mostrando o produto
    session.commit()


# ---------- comandas ----------
@app.get("/Pedido", response_model=List[s.PedidoResposta], dependencies=[LOGADO])
def listar_pedidos(estado: str = "aberto", session: Session = Depends(get_session)):
    consulta = session.query(Pedido).options(selectinload(Pedido.itens).selectinload(ItemPedido.produto))
    if estado != "todos":
        consulta = consulta.filter(Pedido.estado == estado)
    return consulta.order_by(Pedido.id).all()


@app.post("/Pedido", response_model=s.PedidoResposta, status_code=201)
def abrir_comanda(dados: s.PedidoEntrada, usuario: Funcionario = SALAO,
                  session: Session = Depends(get_session)):
    mesa = dados.mesa.strip()
    abertas = session.query(Pedido).filter(Pedido.estado == "aberto").all()
    if any(p.mesa.casefold() == mesa.casefold() for p in abertas):
        raise HTTPException(409, "Já existe uma comanda aberta para essa mesa")
    pedido = Pedido(mesa=mesa, cliente=dados.cliente.strip(),
                    garcom=dados.garcom.strip() or usuario.nome, funcionario_id=usuario.id)
    session.add(pedido)
    session.commit()
    session.refresh(pedido)
    return pedido


@app.get("/Pedido/{id}", response_model=s.PedidoResposta, dependencies=[LOGADO])
def buscar_pedido(id: int, session: Session = Depends(get_session)):
    return buscar(session, Pedido, id, "Comanda não encontrada")


@app.post("/Pedido/{id}/itens", response_model=s.PedidoResposta, status_code=201, dependencies=[SALAO])
def adicionar_itens(id: int, dados: s.NovosItens, session: Session = Depends(get_session)):
    pedido = comanda_aberta(session, id)
    quantidades = {}
    for linha in dados.linhas:
        quantidades[linha.produto_id] = quantidades.get(linha.produto_id, 0) + linha.quantidade
    produtos = {p.id: p for p in session.query(Produto)
                .filter(Produto.id.in_(list(quantidades)), Produto.ativo.is_(True))}
    for produto_id, qtd in quantidades.items():
        produto = produtos.get(produto_id)
        if produto is None:
            raise HTTPException(404, f"Produto {produto_id} não encontrado")
        if produto.estoque < qtd:
            raise HTTPException(409, f"Estoque insuficiente de {produto.nome} (restam {produto.estoque})")
    lote = max((i.lote for i in pedido.itens), default=0) + 1
    for linha in dados.linhas:
        produto = produtos[linha.produto_id]
        setor = produto.categoria.setor
        cozinha = setor != "balcao"  # espetinho e cozinha passam pela cozinha
        for _ in range(linha.quantidade):
            session.add(ItemPedido(
                pedido=pedido, produto=produto, lote=lote, cozinha=cozinha, setor=setor,
                status="fila" if cozinha else "pronto",
                observacao=linha.observacao.strip(), preco_unitario=produto.preco))
    for produto_id, qtd in quantidades.items():
        produtos[produto_id].estoque -= qtd
    session.commit()
    session.refresh(pedido)
    return pedido


@app.patch("/Item/{id}/status", response_model=s.PedidoResposta)
def mudar_status_item(id: int, dados: s.StatusEntrada, usuario: Funcionario = Depends(usuario_atual),
                      session: Session = Depends(get_session)):
    origem, cargos = TRANSICOES[dados.status]
    if not tem_cargo(usuario, *cargos):
        raise HTTPException(403, "Sem permissão")
    item = buscar(session, ItemPedido, id, "Item não encontrado")
    if item.pedido.estado != "aberto":
        raise HTTPException(409, "Esta comanda não está aberta")
    if item.status != origem:
        raise HTTPException(409, "O item já mudou de situação. Atualize a tela")
    aplicar_status(item, dados.status)
    session.commit()
    session.refresh(item.pedido)
    return item.pedido


@app.patch("/Pedido/{id}/lotes/{lote}/status", response_model=s.PedidoResposta)
def mudar_status_lote(id: int, lote: int, dados: s.StatusEntrada,
                      usuario: Funcionario = Depends(usuario_atual),
                      session: Session = Depends(get_session)):
    origem, cargos = TRANSICOES[dados.status]
    if not tem_cargo(usuario, *cargos):
        raise HTTPException(403, "Sem permissão")
    pedido = comanda_aberta(session, id)
    itens = [i for i in pedido.itens
             if i.lote == lote and i.status == origem and (dados.setor is None or i.setor == dados.setor)]
    if not itens:
        raise HTTPException(409, "Nada para atualizar neste pedido. Atualize a tela")
    for item in itens:
        aplicar_status(item, dados.status)
    session.commit()
    session.refresh(pedido)
    return pedido


@app.post("/Item/{id}/cancelar", response_model=s.PedidoResposta, dependencies=[SALAO])
def cancelar_um_item(id: int, session: Session = Depends(get_session)):
    item = buscar(session, ItemPedido, id, "Item não encontrado")
    if item.pedido.estado != "aberto":
        raise HTTPException(409, "Esta comanda não está aberta")
    cancelar_item(item)
    session.commit()
    session.refresh(item.pedido)
    return item.pedido


@app.post("/Pedido/{id}/cancelar", response_model=s.PedidoResposta, dependencies=[SALAO])
def cancelar_comanda(id: int, session: Session = Depends(get_session)):
    pedido = comanda_aberta(session, id)
    for item in pedido.itens:
        cancelar_item(item)
    pedido.estado = "cancelado"
    session.commit()
    session.refresh(pedido)
    return pedido


@app.post("/Pedido/{id}/fechar", response_model=s.VendaResposta, status_code=201, dependencies=[SALAO])
def fechar_comanda(id: int, dados: s.PagamentoEntrada, session: Session = Depends(get_session)):
    pedido = comanda_aberta(session, id)
    total = round(sum(i.preco_unitario for i in pedido.itens if i.status != "cancelado"), 2)
    if total <= 0:
        raise HTTPException(400, "A comanda não tem itens para cobrar")
    pedido.estado = "fechado"
    venda = Venda(pedido=pedido, mesa=pedido.mesa, garcom=pedido.garcom,
                  pagamento=dados.pagamento, total=total)
    session.add(venda)
    session.commit()
    session.refresh(venda)
    return venda


# ---------- vendas e caixa (gerente) ----------
@app.get("/Venda", response_model=List[s.VendaResposta], dependencies=[GERENTE])
def listar_vendas(session: Session = Depends(get_session)):
    return (session.query(Venda)
            .options(selectinload(Venda.pedido).selectinload(Pedido.itens).selectinload(ItemPedido.produto))
            .order_by(Venda.id).all())


@app.get("/Fechamento", response_model=List[s.FechamentoResposta], dependencies=[GERENTE])
def listar_fechamentos(session: Session = Depends(get_session)):
    return session.query(Fechamento).order_by(Fechamento.id).all()


@app.post("/Fechamento", response_model=s.FechamentoResposta, status_code=201)
def registrar_fechamento(dados: s.FechamentoEntrada, usuario: Funcionario = GERENTE,
                         session: Session = Depends(get_session)):
    if session.query(Pedido).filter(Pedido.estado == "aberto").count():
        raise HTTPException(409, "Ainda há comandas abertas. Feche ou cancele antes do fechamento")
    vendas = session.query(Venda).filter(Venda.paga_em >= inicio_do_dia()).all()
    esperado = round(sum(v.total for v in vendas if v.pagamento == "Dinheiro"), 2)
    if abs(dados.dinheiro_contado - esperado) >= 0.01:
        raise HTTPException(400, f"O dinheiro contado não bate com o esperado (R$ {esperado:.2f})")
    fechamento = Fechamento(
        dinheiro_contado=dados.dinheiro_contado, observacao=dados.observacao.strip(),
        total_dia=round(sum(v.total for v in vendas), 2), qtd_comandas=len(vendas),
        funcionario_id=usuario.id)
    session.add(fechamento)
    session.commit()
    session.refresh(fechamento)
    return fechamento
