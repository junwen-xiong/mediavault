"""Web 服务入口 — 委托到 components.server"""
from components.server.app import app, main

if __name__ == "__main__":
    main()
