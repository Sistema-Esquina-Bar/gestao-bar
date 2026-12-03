from pydantic import BaseModel, Field
from datetime import datetime
from typing import List, Literal

from models import Funcionario

class FuncionarioEntrada(BaseModel):
    email: str
    nome: str = Field(min_length=3)
    cpf: str = Field(pattern=r"^\d{11}$")
    data_nascimento: str
    cargo: Literal["garcom", "cozinha", "gerente"]
    senha: str = Field(min_length=8)

class FuncionarioResposta(BaseModel):
    id: int
    nome: str
    email: str
    cargo: Literal["garcom", "cozinha", "gerente"]
    liberado: bool
    class Config:
        from_attributes = True

class Liberacao(BaseModel):
    cargo: Literal["garcom", "cozinha", "gerente"]

class CategoriaEntrada(BaseModel):
    categoria: str

class CategoriaResposta(CategoriaEntrada):
    id: int
    class Config:
        from_attributes = True

class ProdutoEntrada(BaseModel):
    nome: str
    preco: float    
    categoria_id: int
    descrição: str

class ProdutoResposta(ProdutoEntrada):
    id: int
    class Config:
        from_attributes = True

class PedidoProdutoEntrada(BaseModel):
    quantidade: int
    pedido_id: int
    produto_id: int

class PedidoProdutoResposta(PedidoProdutoEntrada):
    id: int
    class Config:
        from_attributes = True

class PedidoEntrada(BaseModel):
    numero_da_mesa: int
    estado_pedido: str
    funcionario_id: int

class PedidoResposta(PedidoEntrada):
    id: int
    data_criacao: datetime
    class Config:
        from_attributes = True