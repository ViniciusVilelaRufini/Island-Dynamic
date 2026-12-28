"""Steps of the installer that need Python. Run elevated, from the installed folder.

    python -m faceid.setup configure <enrolment file>   import the face, then ask for the password
    python -m faceid.setup password                     ask again after changing the Windows password
    python -m faceid.setup testar                       try the password only: installs and stores nothing
    python -m faceid.setup wait                         wait until the service answers
    python -m faceid.setup forgotten                    check that no password is stored any more

The password is typed at a hidden prompt, checked with Windows and stored as an LSA secret.
It is never printed, logged or passed on a command line.
"""
from __future__ import annotations

import getpass
import json
import os
import sys
import time
from pathlib import Path

import pywintypes
import win32api
import win32pipe
import win32con
import win32security
import win32ts

from face_hello import config, cred_vault, i18n
from face_hello.store import FaceStore

ERRORS = {
    1326: "Senha incorreta.",
    1327: "O Windows não aceita senha para esta conta agora (restrição da conta).",
    1909: "A conta está bloqueada temporariamente por excesso de tentativas.",
}


class SetupError(Exception):
    pass


def account() -> str:
    """The signed-in user, refusing an elevation made with somebody else's account."""
    user = cred_vault.current_user()
    session = win32ts.WTSQuerySessionInformation(None, win32ts.WTS_CURRENT_SESSION, win32ts.WTSUserName)
    if user.casefold() != session.casefold():
        raise SetupError("O instalador precisa rodar com a mesma conta que está usando o PC.")
    return user


def check_password(user: str, password: str, domain: str | None = None) -> None:
    token = win32security.LogonUser(user, domain or win32api.GetComputerName(), password,
                                    win32security.LOGON32_LOGON_INTERACTIVE,
                                    win32security.LOGON32_PROVIDER_DEFAULT)
    token.Close()


def ask_password(user: str, attempts: int = 3) -> None:
    print("\nDigite a SENHA da sua conta Microsoft (não o PIN). Nada aparece enquanto você digita.")
    for left in range(attempts - 1, -1, -1):
        password = getpass.getpass("Senha: ")
        if not password:
            raise SetupError("Cancelado: nenhuma senha digitada.")
        try:
            check_password(user, password)
        except pywintypes.error as e:
            print(ERRORS.get(e.winerror, f"O Windows recusou a senha (código {e.winerror})."))
            if e.winerror != 1326 or not left:
                raise SetupError(f"O Windows não confirmou a senha (código {e.winerror}).") from None
            continue
        cred_vault.store_password(user, password)
        print("Senha confirmada e guardada no cofre do Windows.")
        return


def microsoft_account() -> str | None:
    """E-mail that signs in to Windows here, from this session's own token.

    Other Microsoft accounts linked to the PC (mail, store) never appear in the token.
    """
    token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)
    for sid, _ in win32security.GetTokenInformation(token, win32security.TokenGroups):
        try:
            name, domain, _ = win32security.LookupAccountSid(None, sid)
        except pywintypes.error:
            continue
        if domain.casefold() == "microsoftaccount" and "@" in name:
            return name
    return None


def masked(email: str) -> str:
    name, _, host = email.partition("@")
    return f"{name[:3]}***@{host}"


def try_password(user: str) -> str:
    """Tell a typing mistake from a password that Windows does not keep on this PC."""
    print("Este teste não instala nem guarda nada. Use a senha da conta Microsoft, não o PIN.")
    email = microsoft_account()
    print(f"Conta que entra no Windows: {masked(email) if email else 'não identificada'}")
    password = getpass.getpass("Senha (não aparece): ")
    if not password:
        return "CANCELADO: nada foi digitado."
    if password.isdigit():
        print("Aviso: você digitou só números. Isso parece um PIN.")

    def code(name: str, domain: str | None = None) -> int:
        try:
            check_password(name, password, domain)
            return 0
        except pywintypes.error as e:
            return e.winerror

    local = code(user)
    if local == 0:
        return "SENHA CERTA: o instalador vai aceitar."
    online = code(email, "MicrosoftAccount") if email and local == 1326 else None
    if online == 0:
        again = code(user)  # an online sign-in can refresh the copy kept on this PC
        if again == 0:
            return "SENHA CERTA: o Windows atualizou a cópia deste PC. O instalador vai aceitar."
        return f"SENHA CERTA na Microsoft, mas este PC não a reconhece (código {again})."
    return f"RECUSADA (neste PC: {local}, na Microsoft: {online})."


def import_face(user: str, source: Path, target: Path = config.FACE_STORE) -> int:
    templates = FaceStore(source).load().embeddings()
    if not templates:
        raise SetupError("Nenhum rosto cadastrado. Cadastre na janela de teste primeiro.")
    store = FaceStore(target)
    store.update_settings(language="pt", unlock_start_mode="signin")
    for i, embedding in enumerate(templates):
        store.add_profile(user, embedding, replace=i == 0)
    store.save()
    # The lock screen cannot read the store: it takes these from small text files.
    i18n.save_lang_mirror("pt")
    i18n.save_unlock_start_mode_mirror("signin")
    if not (config.LANG_FILE.is_file() and config.UNLOCK_START_MODE_FILE.is_file()):
        raise SetupError("Não foi possível gravar as preferências da tela de bloqueio.")
    return len(templates)


def check_forgotten(user: str) -> None:
    policy = win32security.LsaOpenPolicy(None, win32security.POLICY_GET_PRIVATE_INFORMATION)
    try:
        if win32security.LsaRetrievePrivateData(policy, cred_vault._key(user)):
            raise SetupError("A senha ainda está guardada.")
    except pywintypes.error as e:
        if e.winerror != 2:  # 2 = no such secret, which is what we want
            raise SetupError(f"Não foi possível verificar (código {e.winerror}).") from None
    finally:
        win32security.LsaClose(policy)


def wait_for_service(seconds: float = 90) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            reply = json.loads(win32pipe.CallNamedPipe(config.PIPE_NAME, b'{"cmd":"ping"}', 65536, 2000))
            if reply.get("ready") and reply.get("users"):
                print("Serviço de reconhecimento respondendo.")
                return
        except pywintypes.error:
            pass
        time.sleep(1)
    raise SetupError(f"O serviço não respondeu. Registro: {config.DATA_DIR / 'service.log'}")


def main(argv: list[str]) -> int:
    try:
        if argv == ["testar"]:
            for _ in range(3):
                result = try_password(account())
                print(result + "\n")
                if not result.startswith("RECUSADA"):
                    break
            return 0
        if not config.IS_INSTALLED:
            raise SetupError("Execute a partir da pasta instalada.")
        match argv:
            case ["configure", source]:
                user = account()
                print(f"Conta: {user}. Rosto importado ({import_face(user, Path(source))} modelos).")
                ask_password(user)
            case ["password"]:
                ask_password(account())
            case ["forgotten"]:
                check_forgotten(cred_vault.current_user())
            case ["wait"]:
                wait_for_service()
            case _:
                raise SetupError(__doc__)
    except SetupError as e:
        print(f"ERRO: {e}")
        if os.environ.get("FACEID_MOTIVO"):  # lets the installer report the cause; never the password
            Path(os.environ["FACEID_MOTIVO"]).write_text(str(e), encoding="utf-8-sig")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
