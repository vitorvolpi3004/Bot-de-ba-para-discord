import discord
from discord.ext import commands
from discord.ui import View, Modal, TextInput, Select
import sqlite3
from pathlib import Path
import unicodedata

# ===== CONFIG =====
TOKEN = "MTQ0OTI1NDY1NzY5MTA5NTI0NA.GI4ZzV.64PMI9qHuSOeYIq6gMSZ-gm5qhe0ryNiRP_AaA"
CANAL_MENU_ID = 1449264740151988324
CANAL_LOG_ID = 1449547018643968062
DB_PATH = Path("bau.db")
# ==================

intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)

# ===== NORMALIZA =====
def normalize(text):
    text = text.strip().lower()
    return ''.join(
        c for c in unicodedata.normalize("NFD", text)
        if unicodedata.category(c) != "Mn"
    )

# ===== BANCO =====
def db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS inventory (
            user_id INTEGER,
            item TEXT,
            quantity INTEGER,
            PRIMARY KEY (user_id, item)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS items (
            name TEXT PRIMARY KEY
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS reports (
            user_id INTEGER PRIMARY KEY,
            message_id INTEGER
        )
    """)
    return conn

def get_global_items():
    c = db()
    cur = c.cursor()
    cur.execute("SELECT name FROM items ORDER BY name")
    r = [i[0] for i in cur.fetchall()]
    c.close()
    return r

def item_exists(name):
    c = db()
    cur = c.cursor()
    cur.execute("SELECT 1 FROM items WHERE name=?", (name,))
    ok = cur.fetchone() is not None
    c.close()
    return ok

def add_global_item(name):
    name = normalize(name)
    c = db()
    c.execute("INSERT OR IGNORE INTO items VALUES (?)", (name,))
    c.commit()
    c.close()

def add_item(uid, item, qtd):
    item = normalize(item)
    c = db()
    c.execute("""
        INSERT INTO inventory VALUES (?, ?, ?)
        ON CONFLICT(user_id, item)
        DO UPDATE SET quantity = quantity + excluded.quantity
    """, (uid, item, qtd))
    c.commit()
    c.close()

def remove_item(uid, item, qtd):
    item = normalize(item)
    c = db()
    cur = c.cursor()
    cur.execute("SELECT quantity FROM inventory WHERE user_id=? AND item=?", (uid, item))
    r = cur.fetchone()

    if not r or r[0] < qtd:
        c.close()
        return False

    novo = r[0] - qtd
    if novo == 0:
        cur.execute("DELETE FROM inventory WHERE user_id=? AND item=?", (uid, item))
    else:
        cur.execute(
            "UPDATE inventory SET quantity=? WHERE user_id=? AND item=?",
            (novo, uid, item)
        )

    c.commit()
    c.close()
    return True

def get_user_items(uid):
    c = db()
    cur = c.cursor()
    cur.execute("SELECT item, quantity FROM inventory WHERE user_id=? ORDER BY item", (uid,))
    r = cur.fetchall()
    c.close()
    return r

def get_users_with_item(item):
    item = normalize(item)
    c = db()
    cur = c.cursor()
    cur.execute("SELECT user_id, quantity FROM inventory WHERE item=?", (item,))
    r = cur.fetchall()
    c.close()
    return r

def remove_global_item(item):
    item = normalize(item)
    c = db()
    cur = c.cursor()
    cur.execute("DELETE FROM inventory WHERE item=?", (item,))
    cur.execute("DELETE FROM items WHERE name=?", (item,))
    c.commit()
    c.close()

# ===== BAÚ =====
async def atualizar_bau(user, canal):
    itens = get_user_items(user.id)
    texto = f"📦 **Baú de {user.display_name}**\n"

    if not itens:
        texto += "_Vazio_"
    else:
        for item, qtd in itens:
            texto += f"• **{qtd}** {item}\n"

    c = db()
    cur = c.cursor()
    cur.execute("SELECT message_id FROM reports WHERE user_id=?", (user.id,))
    row = cur.fetchone()

    if row:
        try:
            msg = await canal.fetch_message(row[0])
            await msg.edit(content=texto)
        except:
            msg = await canal.send(texto)
            cur.execute("REPLACE INTO reports VALUES (?, ?)", (user.id, msg.id))
    else:
        msg = await canal.send(texto)
        cur.execute("REPLACE INTO reports VALUES (?, ?)", (user.id, msg.id))

    c.commit()
    c.close()

# ===== MODAL QTD =====
class QuantidadeModal(Modal):
    def __init__(self, acao, item, canal):
        super().__init__(title=f"{acao.capitalize()} {item}")
        self.acao = acao
        self.item = item
        self.canal = canal
        self.qtd = TextInput(label="Quantidade")
        self.add_item(self.qtd)

    async def on_submit(self, interaction):
        try:
            qtd = int(self.qtd.value)
            if qtd <= 0:
                raise ValueError
        except:
            await interaction.response.send_message(
                "❌ Quantidade inválida.",
                ephemeral=True,
                delete_after=3
            )
            return

        if self.acao == "depositar":
            add_item(interaction.user.id, self.item, qtd)
        else:
            if not remove_item(interaction.user.id, self.item, qtd):
                await interaction.response.send_message(
                    "❌ Quantidade insuficiente.",
                    ephemeral=True,
                    delete_after=3
                )
                return

        await interaction.response.send_message(
            "✅ Baú atualizado.",
            ephemeral=True,
            delete_after=3
        )
        await atualizar_bau(interaction.user, self.canal)

# ===== SELECT =====
class ItemSelect(Select):
    def __init__(self, acao, canal):
        self.acao = acao
        self.canal = canal
        super().__init__(
            placeholder="Selecione o item",
            options=[discord.SelectOption(label=i) for i in get_global_items()]
        )

    async def callback(self, interaction):
        await interaction.response.send_modal(
            QuantidadeModal(self.acao, self.values[0], self.canal)
        )
        await interaction.edit_original_response(
            content="⏳ **Exclua essa mensagem para prosseguir.**",
            view=None
        )

# ===== ADMIN =====
class CadastrarItemModal(Modal):
    def __init__(self):
        super().__init__(title="Cadastrar novo item")
        self.nome = TextInput(label="Nome do item")
        self.add_item(self.nome)

    async def on_submit(self, interaction):
        add_global_item(self.nome.value)
        await interaction.response.send_message(
            "✅ Item cadastrado.",
            ephemeral=True,
            delete_after=3
        )

class RemoverItemModal(Modal):
    def __init__(self):
        super().__init__(title="Remover item")
        self.item = TextInput(label="Nome do item")
        self.add_item(self.item)

    async def on_submit(self, interaction):
        item = normalize(self.item.value)

        if not item_exists(item):
            await interaction.response.send_message(
                "❌ Este item não existe.",
                ephemeral=True,
                delete_after=4
            )
            return

        perdas = get_users_with_item(item)
        remove_global_item(item)

        for uid, _ in perdas:
            m = interaction.guild.get_member(uid)
            if m:
                await atualizar_bau(m, interaction.channel)

        canal_log = interaction.guild.get_channel(CANAL_LOG_ID)
        if canal_log:
            texto = (
                f"⚠️ **ITEM REMOVIDO DO SERVIDOR**\n"
                f"• Item: **{item}**\n"
                f"• Removido por: {interaction.user.mention}\n\n"
                f"**Perdas registradas:**\n"
            )
            if perdas:
                for uid, qtd in perdas:
                    m = interaction.guild.get_member(uid)
                    nome = m.display_name if m else f"ID {uid}"
                    texto += f"• **{nome}** perdeu **{qtd}**\n"
            else:
                texto += "_Nenhum jogador possuía este item._"

            await canal_log.send(texto)

        await interaction.response.send_message(
            "✅ Item removido.",
            ephemeral=True,
            delete_after=3
        )

# ===== MENU =====
class Menu(View):
    def __init__(self, canal):
        super().__init__(timeout=None)
        self.canal = canal

    async def send_select(self, interaction, acao):
        v = View()
        v.add_item(ItemSelect(acao, self.canal))
        await interaction.response.send_message(
            "Escolha o item:",
            view=v,
            ephemeral=True
        )

    @discord.ui.button(label="Depositar", style=discord.ButtonStyle.green)
    async def dep(self, interaction, _):
        await self.send_select(interaction, "depositar")

    @discord.ui.button(label="Retirar", style=discord.ButtonStyle.red)
    async def ret(self, interaction, _):
        await self.send_select(interaction, "retirar")

    @discord.ui.button(label="Cadastrar Item", style=discord.ButtonStyle.blurple)
    async def cad(self, interaction, _):
        await interaction.response.send_modal(CadastrarItemModal())

    @discord.ui.button(label="Remover Item", style=discord.ButtonStyle.gray)
    async def rem(self, interaction, _):
        await interaction.response.send_modal(RemoverItemModal())

# ===== READY =====
@bot.event
async def on_ready():
    canal = bot.get_channel(CANAL_MENU_ID)
    await canal.send("📦 **Menu do Baú**", view=Menu(canal))
    print("Bot online.")

bot.run(TOKEN)
