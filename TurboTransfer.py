import os
import socket
import tarfile
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

PORTA_TCP = 5001
PORTA_UDP = 5002
BUFFER = 1024 * 1024  # 1 MB


def obter_ip_local():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
    except Exception:
        ip = "127.0.0.1"
    finally:
        s.close()
    return ip


class TurboTransferApp:
    def __init__(self, root):
        self.root = root
        self.root.title("TurboTransfer - Velocidade Máxima LAN")
        self.root.geometry("500x380")
        self.root.resizable(False, False)

        self.caminho_selecionado = ""
        self.pasta_destino = os.path.join(os.path.expanduser("~"), "Downloads", "TurboTransfer")
        self.servidor_ativo = False
        self.pcs_encontrados = {}  # { "NOME-PC (192.168.1.10)": (ip, ultimo_visto) }
        self.meu_ip = obter_ip_local()
        self.nome_pc = socket.gethostname()

        abas = ttk.Notebook(root)
        self.aba_enviar = ttk.Frame(abas, padding=15)
        self.aba_receber = ttk.Frame(abas, padding=15)
        abas.add(self.aba_enviar, text="  Enviar Arquivos / Pastas  ")
        abas.add(self.aba_receber, text="  Receber Arquivos  ")
        abas.pack(expand=1, fill="both")

        self.montar_aba_enviar()
        self.montar_aba_receber()

        # Inicia escuta em segundo plano para descobrir PCs na rede
        threading.Thread(target=self.escutar_broadcast, daemon=True).start()
        self.atualizar_lista_pcs()

    # ================= DESCOBERTA AUTOMÁTICA (UDP) =================
    def escutar_broadcast(self):
        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        udp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            udp.bind(("", PORTA_UDP))
        except Exception:
            return

        while True:
            try:
                dados, addr = udp.recvfrom(1024)
                msg = dados.decode("utf-8", errors="ignore")
                if msg.startswith("TURBOTRANSFER|"):
                    _, nome_remoto = msg.split("|", 1)
                    ip_remoto = addr[0]
                    if ip_remoto != self.meu_ip:
                        rotulo = f"{nome_remoto} ({ip_remoto})"
                        self.pcs_encontrados[rotulo] = (ip_remoto, time.time())
            except Exception:
                pass

    def anunciar_presenca(self):
        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        udp.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        mensagem = f"TURBOTRANSFER|{self.nome_pc}".encode("utf-8")

        while self.servidor_ativo:
            try:
                udp.sendto(mensagem, ("255.255.255.255", PORTA_UDP))
            except Exception:
                pass
            time.sleep(2)
        udp.close()

    def atualizar_lista_pcs(self):
        agora = time.time()
        # Remove PCs que ficaram offline há mais de 6 segundos
        ativos = {k: v for k, v in self.pcs_encontrados.items() if agora - v[1] < 6}
        self.pcs_encontrados = ativos

        opcoes = list(ativos.keys())
        atual = self.combo_destino.get()
        self.combo_destino["values"] = opcoes

        if opcoes and (not atual or atual not in opcoes):
            self.combo_destino.set(opcoes[0])
        elif not opcoes and atual in self.pcs_encontrados:
            self.combo_destino.set("")

        self.root.after(2000, self.atualizar_lista_pcs)

    # ================= ABA ENVIAR =================
    def montar_aba_enviar(self):
        ttk.Label(
            self.aba_enviar,
            text="PC de destino (detectado automaticamente ou digite o IP):",
            font=("Segoe UI", 9, "bold"),
        ).pack(anchor="w")

        self.combo_destino = ttk.Combobox(self.aba_enviar, font=("Segoe UI", 10))
        self.combo_destino.pack(fill="x", pady=(4, 12))

        frame_botoes = ttk.Frame(self.aba_enviar)
        frame_botoes.pack(fill="x", pady=5)
        ttk.Button(frame_botoes, text="Selecionar Arquivo", command=self.escolher_arquivo).pack(
            side="left", expand=True, fill="x", padx=(0, 5)
        )
        ttk.Button(frame_botoes, text="Selecionar Pasta Inteira", command=self.escolher_pasta).pack(
            side="left", expand=True, fill="x", padx=(5, 0)
        )

        self.lbl_selecionado = ttk.Label(self.aba_enviar, text="Nenhum item selecionado", foreground="gray")
        self.lbl_selecionado.pack(anchor="w", pady=(8, 12))

        self.btn_enviar = ttk.Button(self.aba_enviar, text="INICIAR TRANSFERÊNCIA", command=self.iniciar_envio_thread)
        self.btn_enviar.pack(fill="x", ipady=6)

        self.progresso_envio = ttk.Progressbar(self.aba_enviar, mode="determinate")
        self.progresso_envio.pack(fill="x", pady=(15, 5))

        self.lbl_status_envio = ttk.Label(self.aba_enviar, text="Procurando PCs na rede...", font=("Segoe UI", 9))
        self.lbl_status_envio.pack(anchor="w")

    def escolher_arquivo(self):
        caminho = filedialog.askopenfilename()
        if caminho:
            self.caminho_selecionado = caminho
            self.lbl_selecionado.config(text=f"Arquivo: {os.path.basename(caminho)}", foreground="black")

    def escolher_pasta(self):
        caminho = filedialog.askdirectory()
        if caminho:
            self.caminho_selecionado = caminho
            self.lbl_selecionado.config(text=f"Pasta: {os.path.basename(caminho)}", foreground="black")

    def calcular_tamanho(self, caminho):
        if os.path.isfile(caminho):
            return os.path.getsize(caminho)
        total = 0
        for raiz, _, arquivos in os.walk(caminho):
            for f in arquivos:
                try:
                    total += os.path.getsize(os.path.join(raiz, f))
                except OSError:
                    pass
        return total

    def extrair_ip_selecionado(self):
        valor = self.combo_destino.get().strip()
        if valor in self.pcs_encontrados:
            return self.pcs_encontrados[valor][0]
        if "(" in valor and valor.endswith(")"):
            return valor.split("(")[-1].rstrip(")")
        return valor

    def iniciar_envio_thread(self):
        ip = self.extrair_ip_selecionado()
        if not ip:
            messagebox.showwarning("Aviso", "Selecione um PC da lista ou digite o IP de destino.")
            return
        if not self.caminho_selecionado or not os.path.exists(self.caminho_selecionado):
            messagebox.showwarning("Aviso", "Selecione um arquivo ou pasta válido.")
            return

        self.btn_enviar.config(state="disabled")
        threading.Thread(target=self.enviar_dados, args=(ip, self.caminho_selecionado), daemon=True).start()

    def enviar_dados(self, ip, caminho):
        try:
            self.lbl_status_envio.config(text="Calculando tamanho...")
            tamanho_total = max(self.calcular_tamanho(caminho), 1)
            nome_base = os.path.basename(os.path.normpath(caminho))

            self.lbl_status_envio.config(text=f"Conectando a {ip}...")
            cliente = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            cliente.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            cliente.connect((ip, PORTA_TCP))

            inicio = time.time()
            bytes_enviados = 0
            ultima_atualizacao = 0

            class MonitorFluxo:
                def __init__(self, sock, app):
                    self.sock = sock
                    self.app = app

                def write(self, dados):
                    nonlocal bytes_enviados, ultima_atualizacao
                    self.sock.sendall(dados)
                    bytes_enviados += len(dados)
                    agora = time.time()
                    if agora - ultima_atualizacao >= 0.1:
                        ultima_atualizacao = agora
                        decorrido = max(agora - inicio, 0.001)
                        vel_mb = (bytes_enviados / (1024 * 1024)) / decorrido
                        pct = min((bytes_enviados / tamanho_total) * 100, 100)
                        self.app.progresso_envio["value"] = pct
                        self.app.lbl_status_envio.config(
                            text=f"Enviado: {bytes_enviados / (1024**2):.1f} MB | Velocidade: {vel_mb:.1f} MB/s"
                        )

                def flush(self):
                    pass

            monitor = MonitorFluxo(cliente, self)
            with tarfile.open(fileobj=monitor, mode="w|", bufsize=BUFFER) as tar:
                tar.add(caminho, arcname=nome_base)

            cliente.close()
            self.progresso_envio["value"] = 100
            tempo_total = time.time() - inicio
            self.lbl_status_envio.config(text=f"Concluído em {tempo_total:.1f} segundos!")
            messagebox.showinfo("Sucesso", "Transferência concluída com sucesso!")
        except Exception as e:
            self.lbl_status_envio.config(text="Erro na transferência.")
            messagebox.showerror("Erro", f"Falha ao enviar:\n{e}")
        finally:
            self.btn_enviar.config(state="normal")

    # ================= ABA RECEBER =================
    def montar_aba_receber(self):
        ttk.Label(
            self.aba_receber,
            text=f"Identificação deste PC: {self.nome_pc} ({self.meu_ip})",
            font=("Segoe UI", 9, "bold"),
        ).pack(anchor="w", pady=(0, 10))

        ttk.Label(self.aba_receber, text="Pasta onde os arquivos serão salvos:", font=("Segoe UI", 9)).pack(anchor="w")
        frame_dest = ttk.Frame(self.aba_receber)
        frame_dest.pack(fill="x", pady=(4, 15))
        self.lbl_destino = ttk.Label(frame_dest, text=self.pasta_destino, foreground="blue")
        self.lbl_destino.pack(side="left", fill="x", expand=True)
        ttk.Button(frame_dest, text="Alterar", command=self.alterar_destino).pack(side="right")

        self.btn_servidor = ttk.Button(self.aba_receber, text="ATIVAR MODO RECEBIMENTO", command=self.toggle_servidor)
        self.btn_servidor.pack(fill="x", ipady=6)

        self.lbl_status_receber = ttk.Label(
            self.aba_receber, text="Status: Desativado", font=("Segoe UI", 9, "bold"), foreground="gray"
        )
        self.lbl_status_receber.pack(anchor="w", pady=(15, 0))

    def alterar_destino(self):
        pasta = filedialog.askdirectory()
        if pasta:
            self.pasta_destino = pasta
            self.lbl_destino.config(text=pasta)

    def toggle_servidor(self):
        if not self.servidor_ativo:
            self.servidor_ativo = True
            self.btn_servidor.config(state="disabled", text="VISÍVEL NA REDE E AGUARDANDO...")
            self.lbl_status_receber.config(text="Status: Online e visível para outros PCs!", foreground="green")
            threading.Thread(target=self.rodar_servidor, daemon=True).start()
            threading.Thread(target=self.anunciar_presenca, daemon=True).start()

    def rodar_servidor(self):
        os.makedirs(self.pasta_destino, exist_ok=True)
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        srv.bind(("0.0.0.0", PORTA_TCP))
        srv.listen(1)

        while self.servidor_ativo:
            try:
                conn, addr = srv.accept()
                self.lbl_status_receber.config(text=f"Recebendo dados de {addr[0]}...", foreground="orange")
                fluxo = conn.makefile("rb", buffering=BUFFER)
                with tarfile.open(fileobj=fluxo, mode="r|") as tar:
                    tar.extractall(path=self.pasta_destino)
                conn.close()
                self.lbl_status_receber.config(
                    text=f"Recebido com sucesso de {addr[0]}! Pronto para próximo.", foreground="green"
                )
            except Exception as e:
                self.lbl_status_receber.config(text=f"Erro ao receber: {e}", foreground="red")


if __name__ == "__main__":
    root = tk.Tk()
    app = TurboTransferApp(root)
    root.mainloop()
