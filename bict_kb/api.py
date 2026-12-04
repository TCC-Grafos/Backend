"""API (FastAPI). Camada fina: toda regra está em servico.py.

Rodar:
    export DATABASE_URL=postgresql://usuario@localhost/bict
    uvicorn bict_kb.api:app --reload
Documentação interativa: http://localhost:8000/docs
"""
from __future__ import annotations

import os
from typing import Literal, Optional

from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import servico
from .historico import TAMANHO_MAXIMO, ResultadoImportacao
from .indice import IndiceDiscente
from .repositorio import Repositorio


def get_repo():
    """Uma conexão por requisição. Testes substituem via app.dependency_overrides[get_repo]."""
    import psycopg
    from psycopg.rows import dict_row

    url = os.environ.get("DATABASE_URL")
    if not url:
        raise HTTPException(500, "DATABASE_URL não configurada")
    with psycopg.connect(url, autocommit=True, row_factory=dict_row) as conn:
        yield Repositorio(conn)


class AjusteDocente(BaseModel):
    ajustado_por: str = Field(min_length=2, max_length=120)
    peso: Optional[float] = Field(default=None, ge=0, le=1)
    status: Optional[Literal["proposta", "confirmada", "divergente", "descartada"]] = None
    justificativa: Optional[str] = Field(default=None, max_length=2000)


class ImportacaoOk(BaseModel):
    lote: str
    resultado: ResultadoImportacao


class CalculoIndice(BaseModel):
    resultado_validacao: ResultadoImportacao
    indices: list[IndiceDiscente]


async def _ler(arquivo: UploadFile) -> bytes:
    return await arquivo.read(TAMANHO_MAXIMO + 1)  # o validador acusa ARQUIVO_GRANDE se passar


def criar_app() -> FastAPI:
    app = FastAPI(title="Mapeamento Curricular BICT/UFMA", version="2.0.0")
    app.add_middleware(CORSMiddleware,
                       allow_origins=os.environ.get("BICT_CORS", "http://localhost:3000").split(","),
                       allow_methods=["*"], allow_headers=["*"])

    @app.exception_handler(servico.ErroEntrada)
    async def _erro_entrada(_: Request, e: servico.ErroEntrada):
        return JSONResponse(status_code=422, content={"detail": str(e)})

    @app.exception_handler(servico.NaoEncontrado)
    async def _nao_encontrado(_: Request, e: servico.NaoEncontrado):
        return JSONResponse(status_code=404, content={"detail": str(e)})

    @app.get("/api/saude")
    def saude(repo: Repositorio = Depends(get_repo)):
        return {"ok": True, "versao_base": servico.versao_atual(repo)}

    @app.get("/api/base/versoes")
    def versoes(repo: Repositorio = Depends(get_repo)):
        return repo.versoes()

    @app.get("/api/base/versoes/{rotulo}/grafo")
    def grafo_da_versao(rotulo: str, repo: Repositorio = Depends(get_repo)):
        return servico.grafo_da_versao(repo, rotulo)

    @app.get("/api/grafo")
    def grafo(modo: Literal["aluno", "revisao"] = Query("aluno"), repo: Repositorio = Depends(get_repo)):
        return servico.grafo(repo, modo)

    @app.post("/api/historico/validar", response_model=ResultadoImportacao)
    async def validar(arquivo: UploadFile = File(...), repo: Repositorio = Depends(get_repo)):
        return servico.validar(repo, await _ler(arquivo))

    @app.post("/api/historico/importar", response_model=ImportacaoOk,
              responses={422: {"model": ResultadoImportacao}})
    async def importar(arquivo: UploadFile = File(...), repo: Repositorio = Depends(get_repo)):
        r, lote = servico.importar(repo, await _ler(arquivo))
        if lote is None:
            return JSONResponse(status_code=422, content=r.model_dump())   # nada foi gravado
        return ImportacaoOk(lote=lote, resultado=r)

    @app.post("/api/indice/calcular", response_model=CalculoIndice,
              responses={422: {"model": ResultadoImportacao}})
    async def calcular(arquivo: UploadFile = File(...), repo: Repositorio = Depends(get_repo)):
        """Valida e calcula o índice de todos os discentes do arquivo, SEM gravar."""
        r, indices = servico.calcular_upload(repo, await _ler(arquivo))
        if r.status == "invalido":
            return JSONResponse(status_code=422, content=r.model_dump())
        return CalculoIndice(resultado_validacao=r, indices=indices)

    @app.get("/api/discentes/{id_discente}/indice", response_model=IndiceDiscente)
    def indice(id_discente: str, repo: Repositorio = Depends(get_repo)):
        return servico.indice_discente(repo, id_discente)

    @app.get("/api/discentes/{id_discente}/grafo")
    def grafo_do_discente(id_discente: str, repo: Repositorio = Depends(get_repo)):
        return servico.grafo_discente(repo, id_discente)

    @app.patch("/api/dependencias/{id_}/ajuste")
    def ajustar(id_: int, ajuste: AjusteDocente, repo: Repositorio = Depends(get_repo)):
        return servico.ajustar(repo, id_, ajuste.ajustado_por, ajuste.peso, ajuste.status, ajuste.justificativa)

    @app.delete("/api/dependencias/{id_}/ajuste")
    def remover_ajuste(id_: int, repo: Repositorio = Depends(get_repo)):
        return servico.remover_ajuste(repo, id_)

    return app


app = criar_app()
