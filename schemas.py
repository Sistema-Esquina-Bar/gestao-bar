from datetime import date, datetime
from typing import Annotated, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, PlainSerializer

# datas saem como "2026-12-10T15:00:00Z" para o navegador converter para o horário local
Data = Annotated[datetime, PlainSerializer(lambda d: d.isoformat(timespec="seconds") + "Z", return_type=str)]

Cargo = Literal["garcom", "cozinha", "gerente"]
Setor = Literal["balcao", "espetinho", "cozinha"]
Pagamento = Literal["Dinheiro", "Pix", "Cartão de débito", "Cartão de crédito"]


class Resposta(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- funcionários ----------
class FuncionarioEntrada(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=120)
    nome: str = Field(min_length=3, max_length=100)
    cpf: str = Field(pattern=r"^\d{11}$")
    data_nascimento: date
    senha: str = Field(min_length=8, max_length=72)


class FuncionarioResposta(Resposta):
    id: int
    nome: str
    email: str
    cargo: Cargo
    liberado: bool


class Garcom(Resposta):
    id: int
    nome: str


class Liberacao(BaseModel):
    cargo: Cargo


# ---------- categorias e produtos ----------
class CategoriaEntrada(BaseModel):
    categoria: str = Field(min_length=2, max_length=60)
    setor: Setor = "balcao"

class CategoriaEdicao(BaseModel):
    categoria: Optional[str] = Field(default=None, min_length=2, max_length=60)
    setor: Optional[Setor] = None

class CategoriaResposta(Resposta):
    id: int
    categoria: str
    cozinha: bool
    setor: Setor


class ProdutoEntrada(BaseModel):
    nome: str = Field(min_length=2, max_length=100)
    preco: float = Field(gt=0, le=100000)
    custo: float = Field(default=0, ge=0, le=100000)
    estoque: int = Field(default=0, ge=0, le=1000000)
    minimo_estoque: int = Field(default=5, ge=0, le=1000000)
    categoria_id: int
    descrição: str = ""


class ProdutoEdicao(BaseModel):
    nome: Optional[str] = Field(default=None, min_length=2, max_length=100)
    preco: Optional[float] = Field(default=None, gt=0, le=100000)
    custo: Optional[float] = Field(default=None, ge=0, le=100000)
    estoque: Optional[int] = Field(default=None, ge=0, le=1000000)
    minimo_estoque: Optional[int] = Field(default=None, ge=0, le=1000000)
    categoria_id: Optional[int] = None
    descrição: Optional[str] = None


class ProdutoResposta(Resposta):
    id: int
    nome: str
    preco: float
    custo: float
    estoque: int
    minimo_estoque: int
    categoria_id: int
    descrição: str


class EntradaEstoque(BaseModel):
    quantidade: int = Field(gt=0, le=1000000)


# ---------- comandas ----------
class PedidoEntrada(BaseModel):
    mesa: str = Field(min_length=1, max_length=40)
    cliente: str = Field(default="", max_length=80)
    garcom: str = Field(default="", max_length=100)


class LinhaPedido(BaseModel):
    produto_id: int
    quantidade: int = Field(gt=0, le=99)
    observacao: str = Field(default="", max_length=200)


class NovosItens(BaseModel):
    linhas: List[LinhaPedido] = Field(min_length=1)


class StatusEntrada(BaseModel):
    status: Literal["preparando", "pronto", "entregue"]
    setor: Optional[Literal["espetinho", "cozinha"]] = None  # só para o lote: limita a um setor


class ItemResposta(Resposta):
    id: int
    produto_id: int
    nome: str
    preco: float
    lote: int
    status: str
    observacao: str
    cozinha: bool
    fila_em: Data
    iniciou_em: Optional[Data] = None
    pronto_em: Optional[Data] = None
    setor: str


class PedidoResposta(Resposta):
    id: int
    mesa: str
    cliente: str
    garcom: str
    estado: str
    funcionario_id: int
    data_criacao: Data
    itens: List[ItemResposta]


# ---------- vendas e caixa ----------
class PagamentoEntrada(BaseModel):
    pagamento: Pagamento


class ItemVenda(Resposta):
    produto_id: int
    nome: str
    preco: float
    categoria_id: int


class VendaResposta(Resposta):
    id: int
    pedido_id: int
    mesa: str
    garcom: str
    pagamento: str
    total: float
    paga_em: Data
    itens: List[ItemVenda]


class FechamentoEntrada(BaseModel):
    dinheiro_contado: float = Field(ge=0, le=10000000)
    observacao: str = Field(default="", max_length=300)


class FechamentoResposta(Resposta):
    id: int
    data: Data
    dinheiro_contado: float
    total_dia: float
    qtd_comandas: int
    observacao: str