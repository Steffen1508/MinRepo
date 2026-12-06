"""Opret brugere i hånden:  python create_user.py alice bob"""
import sys

from db import create_user, init_db

if __name__ == "__main__":
    init_db()
    for name in sys.argv[1:] or ["alice", "bob"]:
        print(f"{name:<10} {create_user(name)}")
    print("\nGem nøglerne nu – de gemmes kun som hash i databasen.")
