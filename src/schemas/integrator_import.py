from pydantic import BaseModel


class ImportSummary(BaseModel):
    empresas_criadas: int = 0
    empresas_atualizadas: int = 0
    crms: int = 0
    tabulacoes: int = 0
    campos: int = 0
    message: str = (
        "Importação concluída. As empresas e configurações já podem ser consultadas no PostgreSQL."
    )
