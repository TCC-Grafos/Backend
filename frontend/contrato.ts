// Contrato de dados entre backend (Hugo) e frontend (Raí) – versão 2.0
// Fonte da verdade: bict_kb/{historico,grafo,indice,api}.py. Documentação viva: GET /docs (FastAPI).
//
// Endpoints
//   GET    /api/saude                               -> { ok: true, versao_base: string | null }
//   GET    /api/base/versoes                        -> VersaoBase[]
//   GET    /api/base/versoes/{rotulo}/grafo         -> GrafoCurricular (modo "revisao", como foi carregado)
//   GET    /api/grafo?modo=aluno|revisao            -> GrafoCurricular
//   POST   /api/historico/validar     (multipart "arquivo")  -> ResultadoImportacao
//   POST   /api/historico/importar    (multipart "arquivo")  -> 200 ImportacaoOk | 422 ResultadoImportacao
//   POST   /api/indice/calcular       (multipart "arquivo")  -> 200 CalculoIndice | 422 ResultadoImportacao
//   GET    /api/discentes/{id}/indice                -> IndiceDiscente      (404 sem histórico)
//   GET    /api/discentes/{id}/grafo                 -> GrafoDiscente       (404 sem histórico)
//   PATCH  /api/dependencias/{db_id}/ajuste  body AjusteDocente -> DependenciaEfetiva
//   DELETE /api/dependencias/{db_id}/ajuste          -> DependenciaEfetiva
// Erros de entrada: 422 { detail: string }. Não encontrado: 404 { detail: string }.

// ------------------------------------------------------------------ importação de histórico
export type Situacao =
  | "APROVADO" | "REPROVADO" | "REPROVADO_FALTA"
  | "TRANCADO" | "CANCELADO" | "CURSANDO" | "DISPENSADO";

export type StatusImportacao = "valido" | "valido_com_avisos" | "invalido";

export type CodigoErro =
  | "ARQUIVO_VAZIO" | "ARQUIVO_GRANDE" | "ENCODING"
  | "COLUNA_PROIBIDA" | "COLUNA_DUPLICADA" | "COLUNA_AUSENTE" | "CAMPOS_EXTRAS" | "CAMPO_OBRIGATORIO"
  | "ID_INVALIDO" | "ID_PARECE_MATRICULA" | "CODIGO_INVALIDO" | "PERIODO_INVALIDO"
  | "SITUACAO_INVALIDA" | "NOTA_INVALIDA" | "FREQUENCIA_INVALIDA" | "DUPLICADO";

export type CodigoAviso =
  | "COLUNA_IGNORADA" | "NOTA_AUSENTE" | "NOTA_IGNORADA" | "APROVADO_REPETIDO"
  | "FREQUENCIA_INCOERENTE" | "DISCIPLINA_FORA_DA_BASE";

export interface Ocorrencia<C extends string = string> {
  linha: number | null;   // linha no arquivo (cabeçalho = 1); null = problema do arquivo inteiro
  coluna: string | null;
  codigo: C;
  mensagem: string;       // texto pronto em português
}

export interface RegistroHistorico {
  linha: number;
  id_discente: string;
  codigo_disciplina: string;
  periodo_letivo: string;
  situacao: Situacao;
  nota: number | null;
  frequencia: number | null;
  na_base: boolean;
}

export interface ResultadoImportacao {
  contrato_versao: "1.1";
  status: StatusImportacao;
  resumo: {
    linhas_lidas: number;
    linhas_validas: number;
    linhas_com_erro: number;
    discentes: number;
    disciplinas_fora_da_base: string[];
  };
  erros: Ocorrencia<CodigoErro>[];
  avisos: Ocorrencia<CodigoAviso>[];
  registros: RegistroHistorico[];  // sempre [] quando status === "invalido"
}

export interface ImportacaoOk { lote: string; resultado: ResultadoImportacao; }
export interface CalculoIndice { resultado_validacao: ResultadoImportacao; indices: IndiceDiscente[]; }

export type EstadoTelaImportacao =
  | { tipo: "ocioso" }
  | { tipo: "enviando"; nomeArquivo: string }
  | { tipo: "erro_rede"; mensagem: string }
  | { tipo: "invalido"; resultado: ResultadoImportacao }
  | { tipo: "pronto_para_importar"; resultado: ResultadoImportacao; previa: IndiceDiscente[] }
  | { tipo: "importado"; lote: string; resultado: ResultadoImportacao };

// ------------------------------------------------------------------ versões da base
export interface VersaoBase {
  id: number;
  rotulo: string;          // ex.: "v1.0"
  sha256: string;
  descricao: string | null;
  resumo: { disciplinas: number; topicos: number; dependencias: number; relatos: number;
            estados: Partial<Record<EstadoRelacao, number>> };
  criada_em: string;
  aplicada_em: string;     // a versão atual é a aplicada por último
}

// ------------------------------------------------------------------ grafo
export type Nucleo = "basico" | "diretivo" | "livre" | "segundo_ciclo";
export type TipoDependencia = "prerequisito_formal" | "aconselhada" | "conceitual";
export type EstadoRelacao = "proposta" | "confirmada" | "divergente" | "descartada";
// Estado acadêmico do nó (RF04). "recomendado" virá com o recomendador (RF06) na próxima etapa.
export type StatusNo = "concluido" | "cursando" | "bloqueado" | "disponivel";

export interface NoGrafo {
  data: {
    id: string;
    label: string;
    nucleo: Nucleo;
    periodo_aconselhado: number | null;
    carga_horaria: number;
    ativo?: boolean;                 // só no modo "revisao"
  };
}

export interface NoGrafoDiscente {
  data: NoGrafo["data"] & {
    status: StatusNo;
    alerta_defasagem: boolean;       // cursando sem as bases confirmadas (RF05)
    bases_faltantes: { origem: string; tipo: TipoDependencia; peso: number }[];  // explica bloqueado/alerta
    registros: { codigo: string; periodo_letivo: string; situacao: Situacao }[];
  };
}

export interface ArestaGrafo {
  data: {
    id: string;                      // "ORIGEM->DESTINO:tipo"
    db_id: number | null;            // usar no PATCH de ajuste docente (null no snapshot de versão)
    source: string;                  // disciplina base
    target: string;                  // disciplina que depende dela
    tipo: TipoDependencia;
    peso: number;                    // efetivo (ajuste docente, se houver)
    status_validacao: EstadoRelacao; // efetivo
    ativa: boolean;
    influencia_calculos: boolean;    // true só se ativa E confirmada (ver docs/politica_estados.md)
    origem_relacao: {                // painel "de onde vem esta relação"
      fonte: "ppc" | "ementa" | "relato" | "docente";
      topicos: string[];
      observacao: string | null;
      relatos: string[];             // ids dos relatos da coleta que citam o par
      ajuste_docente: null | { por: string | null; em: string | null; peso_base: number; status_base: EstadoRelacao };
    };
  };
}

export interface GrafoCurricular {
  versao_formato: "2.0";
  modo: "aluno" | "revisao";         // "aluno": só relações que influenciam; "revisao": todas
  versao_base?: string | null;
  nodes: NoGrafo[];
  edges: ArestaGrafo[];
}

export interface GrafoDiscente extends Omit<GrafoCurricular, "nodes"> {
  id_discente: string;
  nodes: NoGrafoDiscente[];
}

// ------------------------------------------------------------------ índice de aderência
export interface IndicePeriodo {
  k: number;                         // k-ésimo semestre regular do discente
  periodos_letivos: string[];        // ex.: ["2025.1"] ou ["2025.1", "2025.3"]
  indice: number | null;             // 0–100; null se nada era esperado até k
  esperadas: number;
  cumpridas_esperadas: number;
  atrasadas: string[];
  adiantadas: string[];
  cursadas: { codigo: string; periodo_letivo: string; situacao: Situacao }[];
  violacoes_ordem: { disciplina: string; base_faltante: string; tipo: TipoDependencia; peso: number }[];
}

export interface IndiceDiscente {
  id_discente: string;
  versao_base: string | null;
  parametros: { regra_periodo: string; situacoes_que_cumprem: Situacao[]; estados_que_influenciam: EstadoRelacao[] };
  indice_atual: number | null;
  periodos: IndicePeriodo[];
  avisos: { codigo: "DISCIPLINA_FORA_DA_BASE" | "APROVACAO_REPETIDA" | "CURSOU_APOS_APROVACAO" | "CURSANDO_ANTIGO"
                    | "SEM_REGISTROS_NA_BASE" | "BASE_SEM_SEQUENCIA";
            mensagem: string; disciplina: string | null; periodo_letivo: string | null }[];
}

// ------------------------------------------------------------------ ajuste docente (RF07)
export interface AjusteDocente {
  ajustado_por: string;
  peso?: number;                     // 0–1
  status?: EstadoRelacao;
  justificativa?: string;
}

export interface DependenciaEfetiva {
  id: number; origem: string; destino: string; tipo: TipoDependencia;
  fonte: string; observacao: string | null; ativa: boolean;
  peso_base: number; status_base: EstadoRelacao;
  peso_docente: number | null; status_docente: EstadoRelacao | null;
  ajustado_por: string | null; ajustado_em: string | null; justificativa_ajuste: string | null;
  topicos: string[];
}
