# Compara um hash rápido com um lento e mostra por que senhas precisam de sal e lentidão.
import hashlib
import os
import time

texto = input("Digite uma palavra de teste (não use uma senha sua): ").encode()

print("\n1. O hash muda todo quando uma letra muda:")
print("  ", hashlib.sha256(texto).hexdigest())
print("  ", hashlib.sha256(texto + b".").hexdigest())

print("\n2. Com sal, a mesma palavra gera hashes diferentes:")
for _ in range(2):
    sal = os.urandom(16)  # Um sal novo para cada pessoa.
    print("  ", hashlib.sha256(sal + texto).hexdigest())

print("\n3. Quantas tentativas por segundo este PC faz, com um núcleo:")
inicio, feitas = time.perf_counter(), 0
while time.perf_counter() - inicio < 1:
    hashlib.sha256(texto).digest()
    feitas += 1
print(f"   SHA-256: {feitas:,}".replace(",", "."))
inicio = time.perf_counter()
hashlib.pbkdf2_hmac("sha256", texto, b"sal de exemplo", 600_000)  # Repete o hash 600 mil vezes.
print(f"   PBKDF2:  {1 / (time.perf_counter() - inicio):.1f}")

print("\nPara praticar: mude 600_000 para 1_000 e veja o que acontece com a segurança.")
