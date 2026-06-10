import tkinter as tk
from tkinter import filedialog, messagebox
import tkinter.ttk as ttk
import pypdf
import pypdfium2 as pdfium
from PIL import Image, ImageTk, ImageDraw
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors
from reportlab.lib.units import cm


MAX_PDFS = 3


class PDFTab:
    """Encapsula o estado e a UI de um único PDF aberto."""

    def __init__(self, notebook, tab_index, on_title_change):
        self.tab_index      = tab_index
        self.on_title_change = on_title_change

        self.pdf_reader    = None
        self.fitz_doc      = None
        self.current_page  = 0
        self.total_pages   = 0
        self.zoom          = 1.5
        self.tk_img        = None
        self._page_words   = []
        self._sel_words    = []
        self._sel_start    = None
        self._sel_rect     = None
        self.filename      = ""

        # Frame principal desta aba
        self.frame = tk.Frame(notebook, bg="#1e1e2e")
        self._build_ui()

    # ── CONSTRUÇÃO DA UI DA ABA ──
    def _build_ui(self):
        tb = tk.Frame(self.frame, bg="#12121f", pady=6)
        tb.pack(fill=tk.X)

        self.btn_abrir = tk.Button(
            tb, text="📂  Abrir PDF", bg="#059669", fg="white",
            font=("Segoe UI", 10, "bold"), relief=tk.FLAT, padx=10, pady=4,
            cursor="hand2", command=self.abrir_pdf)
        self.btn_abrir.pack(side=tk.LEFT, padx=(10, 4))

        ttk.Button(tb, text="◀", width=3,
                   command=self.pagina_anterior).pack(side=tk.LEFT, padx=2)
        ttk.Button(tb, text="▶", width=3,
                   command=self.proxima_pagina).pack(side=tk.LEFT, padx=2)

        tk.Label(tb, text="Ir p/ pág:", bg="#12121f", fg="#94a3b8",
                 font=("Segoe UI", 9)).pack(side=tk.LEFT, padx=(12, 2))
        self.entry_pag = tk.Entry(
            tb, width=5, bg="#2d2d44", fg="white", insertbackground="white",
            font=("Segoe UI", 10), relief=tk.FLAT, justify="center")
        self.entry_pag.pack(side=tk.LEFT, padx=2)
        self.entry_pag.bind("<Return>", self.ir_para_pagina)
        ttk.Button(tb, text="Ir", width=3,
                   command=self.ir_para_pagina).pack(side=tk.LEFT, padx=2)

        self.lbl_pag = tk.Label(tb, text="—  /  —", bg="#12121f",
                                fg="#a78bfa", font=("Segoe UI", 10, "bold"))
        self.lbl_pag.pack(side=tk.LEFT, padx=14)

        self.btn_copiar = tk.Button(
            tb, text="📋 → Notas", bg="#7c3aed", fg="white",
            font=("Segoe UI", 9, "bold"), relief=tk.FLAT, padx=8,
            command=self._emit_copiar, state=tk.DISABLED)
        self.btn_copiar.pack(side=tk.LEFT, padx=8)

        self.lbl_sel = tk.Label(tb, text="", bg="#12121f", fg="#fbbf24",
                                font=("Segoe UI", 9), anchor="w")
        self.lbl_sel.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=4)

        tk.Label(tb, text="Zoom:", bg="#12121f", fg="#94a3b8",
                 font=("Segoe UI", 9)).pack(side=tk.RIGHT, padx=(0, 4))
        self.zoom_var = tk.DoubleVar(value=1.5)
        ttk.Scale(tb, from_=0.5, to=3.0, orient=tk.HORIZONTAL,
                  variable=self.zoom_var, command=self._on_zoom,
                  length=90).pack(side=tk.RIGHT, padx=(0, 10))

        # Canvas
        cf = tk.Frame(self.frame, bg="#2a2a3e")
        cf.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

        self.canvas = tk.Canvas(cf, bg="#2a2a3e", highlightthickness=0,
                                cursor="crosshair")
        vsb = ttk.Scrollbar(cf, orient=tk.VERTICAL,   command=self.canvas.yview)
        hsb = ttk.Scrollbar(cf, orient=tk.HORIZONTAL, command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        vsb.pack(side=tk.RIGHT,  fill=tk.Y)
        hsb.pack(side=tk.BOTTOM, fill=tk.X)
        self.canvas.pack(fill=tk.BOTH, expand=True)

        self.canvas.bind("<MouseWheel>",      self._on_mousewheel)
        self.canvas.bind("<Button-4>",        self._on_mousewheel)
        self.canvas.bind("<Button-5>",        self._on_mousewheel)
        self.canvas.bind("<ButtonPress-1>",   self._sel_press)
        self.canvas.bind("<B1-Motion>",       self._sel_drag)
        self.canvas.bind("<ButtonRelease-1>", self._sel_release)

        # Placeholder vazio
        self._mostrar_placeholder()

    def _mostrar_placeholder(self):
        self.canvas.delete("all")
        w, h = 600, 400
        self.canvas.configure(scrollregion=(0, 0, w, h))
        self.canvas.create_text(
            w // 2, h // 2,
            text="Clique em  📂 Abrir PDF  para começar",
            fill="#3d3d5c", font=("Segoe UI", 14), anchor="center")

    # ── ABRIR PDF ──
    def abrir_pdf(self):
        caminho = filedialog.askopenfilename(filetypes=[("PDF", "*.pdf")])
        if not caminho:
            return
        try:
            self.pdf_reader   = pypdf.PdfReader(caminho)
            self.fitz_doc     = pdfium.PdfDocument(caminho)
            self.total_pages  = len(self.fitz_doc)
            self.current_page = 0
            self.filename     = caminho.split("/")[-1].split("\\")[-1]
            # Título curto para a aba
            short = self.filename[:22] + "…" if len(self.filename) > 24 else self.filename
            self.on_title_change(self.tab_index, short)
            self._mostrar_pagina()
        except Exception as e:
            messagebox.showerror("Erro ao abrir PDF", str(e))

    # ── RENDERIZAR PÁGINA ──
    def _mostrar_pagina(self, highlight_rects=None):
        if not self.fitz_doc:
            return
        page  = self.fitz_doc[self.current_page]
        scale = self.zoom * 96 / 72
        bmp   = page.render(scale=scale, rotation=0)
        img   = bmp.to_pil().convert("RGBA")

        self._carregar_palavras_pagina()

        if highlight_rects:
            overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
            draw    = ImageDraw.Draw(overlay)
            for (x0, y0, x1, y1) in highlight_rects:
                draw.rectangle([x0, y0, x1, y1], fill=(100, 160, 255, 100))
            img = Image.alpha_composite(img, overlay)

        img        = img.convert("RGB")
        self.tk_img = ImageTk.PhotoImage(img)

        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor="nw", image=self.tk_img)
        self.canvas.configure(scrollregion=(0, 0, img.width, img.height))
        self.canvas.yview_moveto(0)
        self.lbl_pag.config(text=f"Pág  {self.current_page + 1}  /  {self.total_pages}")

    def _carregar_palavras_pagina(self):
        self._page_words = []
        if not self.pdf_reader:
            return
        try:
            scale       = self.zoom * 96 / 72
            pdfium_page = self.fitz_doc[self.current_page]
            textpage    = pdfium_page.get_textpage()
            n_rects     = textpage.count_rects()
            page_h      = pdfium_page.get_height()
            for i in range(n_rects):
                rect = textpage.get_rect(i)
                word = textpage.get_text_bounded(*rect).strip()
                if not word:
                    continue
                left, bottom, right, top = rect
                x0 = left  * scale
                y0 = (page_h - top)    * scale
                x1 = right * scale
                y1 = (page_h - bottom) * scale
                self._page_words.append((x0, y0, x1, y1, word))
        except Exception:
            pass

    # ── SELEÇÃO ──
    def _canvas_coords(self, event):
        return self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)

    def _sel_press(self, event):
        self._sel_start = self._canvas_coords(event)
        if self._sel_rect:
            self.canvas.delete(self._sel_rect)
            self._sel_rect = None
        self._sel_words = []
        self.btn_copiar.config(state=tk.DISABLED)
        self.lbl_sel.config(text="")

    def _sel_drag(self, event):
        if not self._sel_start:
            return
        x0, y0 = self._sel_start
        x1, y1 = self._canvas_coords(event)
        if self._sel_rect:
            self.canvas.delete(self._sel_rect)
        self._sel_rect = self.canvas.create_rectangle(
            x0, y0, x1, y1, outline="#60a5fa", width=2, dash=(4, 3), fill="")

    def _sel_release(self, event):
        if not self._sel_start:
            return
        x0, y0 = self._sel_start
        x1, y1 = self._canvas_coords(event)
        self._sel_start = None
        rx0, rx1 = min(x0, x1), max(x0, x1)
        ry0, ry1 = min(y0, y1), max(y0, y1)

        if abs(rx1 - rx0) < 4 and abs(ry1 - ry0) < 4:
            self._mostrar_pagina()
            return

        hits, hit_rects = [], []
        for (wx0, wy0, wx1, wy1, word) in self._page_words:
            if wx1 < rx0 or wx0 > rx1 or wy1 < ry0 or wy0 > ry1:
                continue
            hits.append(word)
            hit_rects.append((wx0, wy0, wx1, wy1))

        self._sel_words = hits
        if self._sel_rect:
            self.canvas.delete(self._sel_rect)
            self._sel_rect = None

        if hits:
            self._mostrar_pagina(highlight_rects=hit_rects)
            preview = " ".join(hits)
            short   = preview[:60] + ("…" if len(preview) > 60 else "")
            self.lbl_sel.config(text=f'"{short}"')
            self.btn_copiar.config(state=tk.NORMAL)
            self.canvas.winfo_toplevel().clipboard_clear()
            self.canvas.winfo_toplevel().clipboard_append(preview)
        else:
            self._mostrar_pagina()
            self.lbl_sel.config(text="Nenhum texto nessa área")
            self.btn_copiar.config(state=tk.DISABLED)

    def _emit_copiar(self):
        """Chamado quando o usuário clica em '→ Notas'; delega para o app principal."""
        if hasattr(self, "_copiar_callback") and self._copiar_callback:
            self._copiar_callback(" ".join(self._sel_words))

    # ── NAVEGAÇÃO ──
    def _reset_sel(self):
        self._sel_words = []
        self.btn_copiar.config(state=tk.DISABLED)
        self.lbl_sel.config(text="")

    def pagina_anterior(self):
        if self.fitz_doc and self.current_page > 0:
            self.current_page -= 1
            self._reset_sel()
            self._mostrar_pagina()

    def proxima_pagina(self):
        if self.fitz_doc and self.current_page < self.total_pages - 1:
            self.current_page += 1
            self._reset_sel()
            self._mostrar_pagina()

    def ir_para_pagina(self, event=None):
        if not self.fitz_doc:
            return
        try:
            n = int(self.entry_pag.get()) - 1
            if 0 <= n < self.total_pages:
                self.current_page = n
                self._reset_sel()
                self._mostrar_pagina()
            else:
                messagebox.showwarning("Página inválida",
                                       f"Escolha entre 1 e {self.total_pages}.")
        except ValueError:
            messagebox.showwarning("Entrada inválida", "Digite um número válido.")

    def _on_zoom(self, val):
        self.zoom = float(val)
        self._reset_sel()
        self._mostrar_pagina()

    def _on_mousewheel(self, event):
        if event.num == 4 or event.delta > 0:
            self.canvas.yview_scroll(-1, "units")
        else:
            self.canvas.yview_scroll(1, "units")


# ──────────────────────────────────────────────────────────────────────────────
class LeitorPDFAvancado:
    def __init__(self, root):
        self.root = root
        self.root.title("Estudo Dinâmico — Leitor PDF & Anotações")
        self.root.geometry("1400x860")
        self.root.configure(bg="#1e1e2e")

        self._aplicar_estilos()
        self._configurar_interface()

    # ── ESTILOS ──
    def _aplicar_estilos(self):
        s = ttk.Style()
        s.theme_use("clam")
        s.configure("TFrame",        background="#1e1e2e")
        s.configure("TButton",       background="#7c3aed", foreground="white",
                    font=("Segoe UI", 10, "bold"), relief="flat", padding=6)
        s.map("TButton",             background=[("active", "#6d28d9")])
        s.configure("Green.TButton", background="#059669", foreground="white",
                    font=("Segoe UI", 10, "bold"), padding=6)
        s.map("Green.TButton",       background=[("active", "#047857")])
        s.configure("Red.TButton",   background="#dc2626", foreground="white",
                    font=("Segoe UI", 10, "bold"), padding=6)
        s.map("Red.TButton",         background=[("active", "#b91c1c")])
        s.configure("TLabel",        background="#1e1e2e", foreground="#e2e8f0",
                    font=("Segoe UI", 10))
        s.configure("TEntry",        fieldbackground="#2d2d44", foreground="white",
                    font=("Segoe UI", 10))
        # Estilo das abas do Notebook
        s.configure("PDF.TNotebook",         background="#12121f", borderwidth=0)
        s.configure("PDF.TNotebook.Tab",     background="#2d2d44", foreground="#94a3b8",
                    font=("Segoe UI", 9, "bold"), padding=[12, 5])
        s.map("PDF.TNotebook.Tab",
              background=[("selected", "#7c3aed"), ("active", "#4c3080")],
              foreground=[("selected", "white"),   ("active", "#e2e8f0")])

    # ── INTERFACE PRINCIPAL ──
    def _configurar_interface(self):
        topbar = tk.Frame(self.root, bg="#12121f", height=48)
        topbar.pack(fill=tk.X, side=tk.TOP)
        tk.Label(topbar, text="📚  Estudo Dinâmico", bg="#12121f", fg="#a78bfa",
                 font=("Segoe UI", 14, "bold")).pack(side=tk.LEFT, padx=16, pady=10)

        # Botão global para adicionar aba de PDF
        self.btn_novo_pdf = tk.Button(
            topbar, text="＋ Novo PDF", bg="#7c3aed", fg="white",
            font=("Segoe UI", 10, "bold"), relief=tk.FLAT, padx=12, pady=6,
            cursor="hand2", command=self._adicionar_aba_pdf)
        self.btn_novo_pdf.pack(side=tk.LEFT, padx=8)

        self.lbl_max = tk.Label(
            topbar, text=f"(máx. {MAX_PDFS} PDFs)", bg="#12121f", fg="#64748b",
            font=("Segoe UI", 9))
        self.lbl_max.pack(side=tk.LEFT)

        self.paned = tk.PanedWindow(self.root, orient=tk.HORIZONTAL,
                                    bg="#1e1e2e", sashwidth=6, sashpad=2)
        self.paned.pack(fill=tk.BOTH, expand=True)

        self._criar_painel_pdfs()
        self._criar_painel_notas()

    # ── PAINEL PDFs (notebook com abas) ──
    def _criar_painel_pdfs(self):
        outer = tk.Frame(self.paned, bg="#1e1e2e")
        self.paned.add(outer, minsize=580)

        self.notebook = ttk.Notebook(outer, style="PDF.TNotebook")
        self.notebook.pack(fill=tk.BOTH, expand=True)

        self.pdf_tabs: list[PDFTab] = []

        # Começa com uma aba vazia
        self._criar_aba(index=0)

    def _criar_aba(self, index: int):
        label = f"PDF {index + 1}"
        tab = PDFTab(self.notebook, index, self._atualizar_titulo_aba)
        tab._copiar_callback = self._copiar_texto_para_notas
        self.pdf_tabs.append(tab)
        self.notebook.add(tab.frame, text=label)
        self.notebook.select(tab.frame)
        self._atualizar_botao_novo()
        return tab

    def _adicionar_aba_pdf(self):
        n = len(self.pdf_tabs)
        if n >= MAX_PDFS:
            messagebox.showinfo(
                "Limite atingido",
                f"Você já abriu {MAX_PDFS} PDFs.\n"
                "Feche uma aba para abrir outro.")
            return
        tab = self._criar_aba(index=n)
        # Abre logo o diálogo de arquivo
        tab.abrir_pdf()

    def _atualizar_titulo_aba(self, index: int, titulo: str):
        # Encontra o frame da aba pelo índice
        for i, tab in enumerate(self.pdf_tabs):
            if tab.tab_index == index:
                self.notebook.tab(tab.frame, text=f"📄 {titulo}")
                break

    def _atualizar_botao_novo(self):
        if len(self.pdf_tabs) >= MAX_PDFS:
            self.btn_novo_pdf.config(state=tk.DISABLED, bg="#3d3d5c")
        else:
            self.btn_novo_pdf.config(state=tk.NORMAL, bg="#7c3aed")

    # ── COPIAR TEXTO PARA NOTAS ──
    def _copiar_texto_para_notas(self, texto: str):
        if not texto:
            return
        self.text_area.insert(tk.END, "\n" + texto + "\n")
        self.text_area.see(tk.END)

    # ── PAINEL NOTAS ──
    def _criar_painel_notas(self):
        frame = tk.Frame(self.paned, bg="#1e1e2e")
        self.paned.add(frame, minsize=380)

        tb = tk.Frame(frame, bg="#12121f", pady=6)
        tb.pack(fill=tk.X)

        tk.Label(tb, text="📝  Anotações", bg="#12121f", fg="#f472b6",
                 font=("Segoe UI", 11, "bold")).pack(side=tk.LEFT, padx=10)
        ttk.Button(tb, text="💾 Salvar .txt",
                   command=self._salvar_notas).pack(side=tk.RIGHT, padx=4)
        ttk.Button(tb, text="📂 Abrir .txt",
                   command=self._abrir_notas).pack(side=tk.RIGHT, padx=4)
        ttk.Button(tb, text="📄 Exportar PDF", style="Red.TButton",
                   command=self._exportar_notas_pdf).pack(side=tk.RIGHT, padx=4)

        fmt_bar = tk.Frame(frame, bg="#16162a", pady=4)
        fmt_bar.pack(fill=tk.X)
        self._criar_botoes_formatacao(fmt_bar)

        txt_frame = tk.Frame(frame, bg="#1e1e2e")
        txt_frame.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

        sb = ttk.Scrollbar(txt_frame)
        sb.pack(side=tk.RIGHT, fill=tk.Y)

        self.text_area = tk.Text(
            txt_frame, wrap=tk.WORD, font=("Georgia", 13),
            bg="#1c1c2e", fg="#e2e8f0", insertbackground="#a78bfa",
            selectbackground="#7c3aed", selectforeground="white",
            padx=16, pady=16, relief=tk.FLAT, yscrollcommand=sb.set,
            spacing1=2, spacing3=2)
        self.text_area.pack(fill=tk.BOTH, expand=True)
        sb.config(command=self.text_area.yview)

        self.text_area.tag_configure("bold",      font=("Georgia", 13, "bold"))
        self.text_area.tag_configure("italic",    font=("Georgia", 13, "italic"))
        self.text_area.tag_configure("underline", underline=True)
        self.text_area.tag_configure("h1",        font=("Segoe UI", 18, "bold"),
                                     foreground="#a78bfa", spacing1=8, spacing3=4)
        self.text_area.tag_configure("h2",        font=("Segoe UI", 14, "bold"),
                                     foreground="#f472b6", spacing1=6, spacing3=2)
        self.text_area.tag_configure("highlight", background="#fbbf24",
                                     foreground="#1e1e2e")
        self.text_area.tag_configure("code",      font=("Consolas", 12),
                                     background="#2d2d44", foreground="#86efac")
        self.text_area.tag_configure("quote",     foreground="#94a3b8",
                                     lmargin1=24, lmargin2=24,
                                     font=("Georgia", 13, "italic"))

    def _criar_botoes_formatacao(self, parent):
        cfg = dict(bg="#2d2d44", fg="#e2e8f0", relief=tk.FLAT, padx=8, pady=3,
                   font=("Segoe UI", 9, "bold"), cursor="hand2", bd=0)
        botoes = [
            ("B",       lambda: self._toggle_tag("bold"),          "#7c3aed"),
            ("I",       lambda: self._toggle_tag("italic"),        "#7c3aed"),
            ("U",       lambda: self._toggle_tag("underline"),     "#7c3aed"),
            ("H1",      lambda: self._aplicar_tag_linha("h1"),     "#a78bfa"),
            ("H2",      lambda: self._aplicar_tag_linha("h2"),     "#f472b6"),
            ("🖊 Mark", lambda: self._toggle_tag("highlight"),     "#d97706"),
            ("< >",     lambda: self._toggle_tag("code"),          "#059669"),
            (" ❝ ",     lambda: self._toggle_tag("quote"),         "#64748b"),
        ]
        for txt, cmd, cor in botoes:
            b = tk.Button(parent, text=txt, command=cmd, **cfg)
            b.configure(activebackground=cor, activeforeground="white")
            b.pack(side=tk.LEFT, padx=3)

    # ── FORMATAÇÃO ──
    def _toggle_tag(self, tag):
        try:
            s = self.text_area.index(tk.SEL_FIRST)
            e = self.text_area.index(tk.SEL_LAST)
        except tk.TclError:
            return
        if tag in self.text_area.tag_names(s):
            self.text_area.tag_remove(tag, s, e)
        else:
            self.text_area.tag_add(tag, s, e)

    def _aplicar_tag_linha(self, tag):
        s = self.text_area.index("insert linestart")
        e = self.text_area.index("insert lineend")
        for t in ("h1", "h2"):
            self.text_area.tag_remove(t, s, e)
        self.text_area.tag_add(tag, s, e)

    # ── SALVAR / ABRIR NOTAS ──
    def _salvar_notas(self):
        p = filedialog.asksaveasfilename(defaultextension=".txt",
                                         filetypes=[("Texto", "*.txt")])
        if p:
            try:
                with open(p, "w", encoding="utf-8") as f:
                    f.write(self.text_area.get("1.0", tk.END))
                messagebox.showinfo("Sucesso", "Anotações salvas!")
            except Exception as e:
                messagebox.showerror("Erro", str(e))

    def _abrir_notas(self):
        p = filedialog.askopenfilename(filetypes=[("Texto", "*.txt")])
        if p:
            try:
                with open(p, "r", encoding="utf-8") as f:
                    self.text_area.delete("1.0", tk.END)
                    self.text_area.insert(tk.END, f.read())
            except Exception as e:
                messagebox.showerror("Erro", str(e))

    # ── EXPORTAR NOTAS PDF ──
    def _exportar_notas_pdf(self):
        texto = self.text_area.get("1.0", tk.END).strip()
        if not texto:
            messagebox.showwarning("Vazio", "As anotações estão vazias.")
            return
        p = filedialog.asksaveasfilename(defaultextension=".pdf",
                                          filetypes=[("PDF", "*.pdf")])
        if not p:
            return
        try:
            doc    = SimpleDocTemplate(p, pagesize=A4,
                                       rightMargin=2*cm, leftMargin=2*cm,
                                       topMargin=2*cm,  bottomMargin=2*cm)
            styles = getSampleStyleSheet()
            normal = ParagraphStyle("N", parent=styles["Normal"],
                                    fontName="Helvetica", fontSize=11,
                                    leading=16, textColor=colors.HexColor("#222222"),
                                    spaceAfter=6)
            titulo = ParagraphStyle("T", parent=styles["Heading1"],
                                    fontName="Helvetica-Bold", fontSize=20,
                                    textColor=colors.HexColor("#6d28d9"), spaceAfter=14)
            rodape = ParagraphStyle("R", parent=styles["Normal"],
                                    fontSize=8, textColor=colors.HexColor("#94a3b8"),
                                    alignment=1)
            story = [Paragraph("Minhas Anotacoes", titulo), Spacer(1, 0.4*cm)]
            for linha in texto.split("\n"):
                l = linha.strip()
                story.append(Spacer(1, 0.2*cm) if not l else Paragraph(l, normal))
            story += [Spacer(1, 1*cm),
                      Paragraph("Exportado pelo Estudo Dinamico", rodape)]
            doc.build(story)
            messagebox.showinfo("Sucesso", f"PDF exportado:\n{p}")
        except Exception as e:
            messagebox.showerror("Erro ao exportar", str(e))


# ──────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    root = tk.Tk()
    app  = LeitorPDFAvancado(root)
    root.mainloop()
