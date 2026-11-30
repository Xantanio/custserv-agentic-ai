"""Controle do ambiente de medição (D35).

Achado da 6b: o Windows suspendeu o notebook no meio de uma execução; o tempo de
parede registrou 806 s e a execução foi perdida. Durante uma avaliação, pedimos
ao sistema operacional que não entre em suspensão por inatividade.

Limites: não impede a suspensão por ação do usuário (fechar a tampa, menu
Iniciar). Fora do Windows, é um no-op registrado como "indisponível"; no Linux,
rodar a avaliação sob `systemd-inhibit` tem o mesmo efeito.
"""

import sys
from contextlib import contextmanager
from typing import Iterator

# Flags de SetThreadExecutionState (WinBase.h)
ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001


@contextmanager
def keep_awake() -> Iterator[str]:
    """Impede a suspensão por inatividade enquanto o bloco roda. Devolve o modo aplicado."""
    if sys.platform != "win32":
        yield "indisponível (não Windows; use systemd-inhibit no Linux)"
        return

    import ctypes

    kernel32 = ctypes.windll.kernel32
    previous = kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
    try:
        yield "windows:SetThreadExecutionState(ES_SYSTEM_REQUIRED)" if previous else "falhou ao aplicar"
    finally:
        kernel32.SetThreadExecutionState(ES_CONTINUOUS)  # devolve o controle ao sistema
