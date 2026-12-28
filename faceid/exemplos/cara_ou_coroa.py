"""Cara ou coroa"""
import random


def executar(ilha):
    ilha.avisar(random.choice(["Cara", "Coroa"]), "Cara ou coroa")
