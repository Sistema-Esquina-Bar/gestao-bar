from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import relationship
from database import Base


def agora():
    # horário UTC guardado sem fuso; a API devolve com "Z" no final
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Funcionario(Base):
    __tablename__ = "funcionario"

    id = Column(Integer, primary_key=True, autoincrement=True)
    email = Column(String, nullable=False, unique=True)
    nome = Column(String, nullable=False)
    cpf = Column(String(11), nullable=False, unique=True)
    data_nascimento = Column(String, nullable=False)
    cargo = Column(String, nullable=False)
    senha = Column(String, nullable=False)
    liberado = Column(Boolean, nullable=False, default=False)

    pedidos = relationship("Pedido", back_populates="funcionario")  # sem cascade: o histórico fica


class Categoria(Base):
    __tablename__ = "categoria"

    id = Column(Integer, primary_key=True, autoincrement=True)
    categoria = Column(String, nullable=False, unique=True)
    cozinha = Column(Boolean, nullable=False, default=False) 
    setor = Column(String, nullable=False, default="balcao")  # True = o item passa pela cozinha

    produtos = relationship("Produto", back_populates="categoria")


class Produto(Base):
    __tablename__ = "produto"

    id = Column(Integer, primary_key=True, autoincrement=True)
    nome = Column(String, nullable=False)
    preco = Column(Float, nullable=False)
    descrição = Column(String, nullable=False, default="")
    custo = Column(Float, nullable=False, default=0)
    estoque = Column(Integer, nullable=False, default=0)
    minimo_estoque = Column(Integer, nullable=False, default=5)
    ativo = Column(Boolean, nullable=False, default=True)  # "excluir" apenas desativa
    categoria_id = Column(Integer, ForeignKey("categoria.id"), nullable=False)

    categoria = relationship("Categoria", back_populates="produtos")
    itens = relationship("ItemPedido", back_populates="produto")


class Pedido(Base):  # no front, é a "comanda"
    __tablename__ = "pedido"

    id = Column(Integer, primary_key=True, autoincrement=True)
    mesa = Column(String, nullable=False)
    cliente = Column(String, nullable=False, default="")
    garcom = Column(String, nullable=False, default="")
    estado = Column(String, nullable=False, default="aberto")  # aberto, fechado, cancelado
    funcionario_id = Column(Integer, ForeignKey("funcionario.id"), nullable=False)
    data_criacao = Column(DateTime, nullable=False, default=agora)

    funcionario = relationship("Funcionario", back_populates="pedidos")
    itens = relationship("ItemPedido", back_populates="pedido", order_by="ItemPedido.id",
                         cascade="all, delete-orphan")
    venda = relationship("Venda", back_populates="pedido", uselist=False)


class ItemPedido(Base):  # uma linha por unidade
    __tablename__ = "item_pedido"

    id = Column(Integer, primary_key=True, autoincrement=True)
    pedido_id = Column(Integer, ForeignKey("pedido.id"), nullable=False)
    produto_id = Column(Integer, ForeignKey("produto.id"), nullable=False)
    lote = Column(Integer, nullable=False)  # itens enviados juntos formam um "pedido" na cozinha
    status = Column(String, nullable=False)  # fila, preparando, pronto, entregue, cancelado
    observacao = Column(String, nullable=False, default="")
    preco_unitario = Column(Float, nullable=False)  # preço no momento da venda
    cozinha = Column(Boolean, nullable=False)
    setor = Column(String, nullable=False, default="balcao")  # True = o item passa pela cozinha
    criado_em = Column(DateTime, nullable=False, default=agora)
    iniciou_em = Column(DateTime)
    pronto_em = Column(DateTime)
    setor = Column(String, nullable=False, default="balcao")  # True = o item passa pela cozinha

    pedido = relationship("Pedido", back_populates="itens")
    produto = relationship("Produto", back_populates="itens")

    @property
    def nome(self):
        return self.produto.nome

    @property
    def preco(self):
        return self.preco_unitario

    @property
    def fila_em(self):
        return self.criado_em

    @property
    def categoria_id(self):
        return self.produto.categoria_id


class Venda(Base):
    __tablename__ = "venda"

    id = Column(Integer, primary_key=True, autoincrement=True)
    pedido_id = Column(Integer, ForeignKey("pedido.id"), nullable=False, unique=True)
    mesa = Column(String, nullable=False)
    garcom = Column(String, nullable=False)
    pagamento = Column(String, nullable=False)
    total = Column(Float, nullable=False)
    paga_em = Column(DateTime, nullable=False, default=agora)

    pedido = relationship("Pedido", back_populates="venda")

    @property
    def itens(self):
        return [i for i in self.pedido.itens if i.status != "cancelado"]


class Fechamento(Base):
    __tablename__ = "fechamento"

    id = Column(Integer, primary_key=True, autoincrement=True)
    data = Column(DateTime, nullable=False, default=agora)
    dinheiro_contado = Column(Float, nullable=False)
    total_dia = Column(Float, nullable=False)
    qtd_comandas = Column(Integer, nullable=False)
    observacao = Column(String, nullable=False, default="")
    funcionario_id = Column(Integer, ForeignKey("funcionario.id"), nullable=False)