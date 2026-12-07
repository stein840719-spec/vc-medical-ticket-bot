import os, asyncio, io, html, re
import discord
from discord.ext import commands
from discord import app_commands

GUILD = discord.Object(id=int(os.getenv('GUILD_ID','1579474334920216576')))
KINDS = {'bewerbung': ('📋 Bewerbung',4), 'fragen': ('❓ Fragen',5), 'beschwerde': ('⚠️ Beschwerde',3)}
ROLES = ['01 - Chief of Medic','02 - Deputy Chief of Medic','03 - Medical Director','04 - Personalleitung','05 - Ausbilder']
lock = asyncio.Lock()
intents = discord.Intents.default()
intents.message_content = True

def staff(guild, kind):
    return [r for r in guild.roles if r.name in ROLES[:KINDS[kind][1]]]

def info(channel):
    m = re.fullmatch(r'VC:(\d+):(bewerbung|fragen|beschwerde)(?::(\d+))?', channel.topic or '')
    return m.groups() if m else None

def allowed(i, kind):
    return i.user.guild_permissions.administrator or any(r in staff(i.guild,kind) for r in i.user.roles)

async def category(guild, name):
    c = discord.utils.get(guild.categories,name=name)
    if c: return c
    return await guild.create_category(name,overwrites={guild.default_role:discord.PermissionOverwrite(view_channel=False),guild.me:discord.PermissionOverwrite(view_channel=True,manage_channels=True)})

async def logs(guild):
    c = await category(guild,'🔒 TICKET-VERWALTUNG')
    ch = discord.utils.get(c.text_channels,name='ticket-logs')
    ow = {guild.default_role:discord.PermissionOverwrite(view_channel=False),guild.me:discord.PermissionOverwrite(view_channel=True,send_messages=True,attach_files=True)}
    ow.update({r:discord.PermissionOverwrite(view_channel=True,read_message_history=True) for r in staff(guild,'beschwerde')})
    if ch: await ch.edit(overwrites=ow); return ch
    return await c.create_text_channel('ticket-logs',overwrites=ow)

async def create(i,kind,details):
    await i.response.defer(ephemeral=True,thinking=True)
    async with lock:
        g=i.guild
        if not staff(g,kind): return await i.followup.send('Keine zuständige Rolle gefunden. Bitte die Direktion kontaktieren.',ephemeral=True)
        for ch in g.text_channels:
            data=info(ch)
            if data and data[:2]==(str(i.user.id),kind): return await i.followup.send(f'Du hast bereits ein Ticket: {ch.mention}',ephemeral=True)
        c=await category(g,{'bewerbung':'📨 BEWERBUNGSTICKETS','fragen':'💬 SUPPORTTICKETS','beschwerde':'⚠️ BESCHWERDETICKETS'}[kind])
        ow={g.default_role:discord.PermissionOverwrite(view_channel=False),g.me:discord.PermissionOverwrite(view_channel=True,send_messages=True,manage_channels=True,read_message_history=True),i.user:discord.PermissionOverwrite(view_channel=True,send_messages=True,read_message_history=True,attach_files=True)}
        ow.update({r:discord.PermissionOverwrite(view_channel=True,send_messages=True,read_message_history=True) for r in staff(g,kind)})
        ch=await c.create_text_channel(f'{kind}-{i.id}',topic=f'VC:{i.user.id}:{kind}',overwrites=ow)
        await ch.send(' '.join(r.mention for r in staff(g,kind))+' '+i.user.mention,allowed_mentions=discord.AllowedMentions(roles=True,users=True))
        await ch.send(embed=discord.Embed(title=KINDS[kind][0],description=details,color=0xb91c1c),view=Controls())
        await i.followup.send(f'Dein Ticket: {ch.mention}',ephemeral=True)

class Application(discord.ui.Modal,title='Bewerbung – VC Medical'):
    name=discord.ui.TextInput(label='IC Name und Alter',max_length=100)
    license=discord.ui.TextInput(label='Führerschein und straffrei?',max_length=200)
    motivation=discord.ui.TextInput(label='Motivation und Erfahrung',style=discord.TextStyle.paragraph,max_length=1500)
    availability=discord.ui.TextInput(label='Onlinezeiten',max_length=200)
    async def on_submit(self,i):
        await create(i,'bewerbung', '\n\n'.join(f'**{x.label}**\n{x.value}' for x in self.children))

class Inquiry(discord.ui.Modal):
    details=discord.ui.TextInput(label='Dein Anliegen',style=discord.TextStyle.paragraph,max_length=2000)
    def __init__(self,kind):
        super().__init__(title=KINDS[kind][0]); self.kind=kind
    async def on_submit(self,i): await create(i,self.kind,self.details.value)

class Panel(discord.ui.View):
    def __init__(self): super().__init__(timeout=None)
    @discord.ui.button(label='Bewerbung',emoji='📋',style=discord.ButtonStyle.success,custom_id='vc:apply')
    async def apply(self,i,b): await i.response.send_modal(Application())
    @discord.ui.button(label='Fragen',emoji='❓',style=discord.ButtonStyle.primary,custom_id='vc:ask')
    async def ask(self,i,b): await i.response.send_modal(Inquiry('fragen'))
    @discord.ui.button(label='Beschwerden',emoji='⚠️',style=discord.ButtonStyle.danger,custom_id='vc:complaint')
    async def complaint(self,i,b): await i.response.send_modal(Inquiry('beschwerde'))

class Confirm(discord.ui.View):
    def __init__(self,user): super().__init__(timeout=60); self.user=user
    @discord.ui.button(label='Endgültig schließen',style=discord.ButtonStyle.danger)
    async def close(self,i,b):
        if i.user.id!=self.user: return await i.response.send_message('Nicht berechtigt.',ephemeral=True)
        await i.response.defer(ephemeral=True,thinking=True)
        async with lock:
            data=info(i.channel)
            if not data or not allowed(i,data[1]): return await i.followup.send('Nicht berechtigt.',ephemeral=True)
            rows=['<!doctype html><meta charset="utf-8"><title>VC Ticket</title><h1>'+html.escape(i.channel.name)+'</h1>']
            async for m in i.channel.history(limit=None,oldest_first=True):
                content=m.content+'\n'+'\n'.join(str(e.to_dict()) for e in m.embeds)+'\n'+'\n'.join(a.url for a in m.attachments)
                rows.append('<p><b>'+html.escape(str(m.author))+'</b> '+str(m.created_at)+'</p><pre style="white-space:pre-wrap">'+html.escape(content)+'</pre>')
            payload='\n'.join(rows).encode()
            if len(payload)>i.guild.filesize_limit: return await i.followup.send('Transcript zu groß. Ticket bleibt erhalten.',ephemeral=True)
            ch=await logs(i.guild)
            await ch.send(f'Ticket {i.channel.name} geschlossen durch {i.user}.',file=discord.File(io.BytesIO(payload),filename=f'{i.channel.name}.html'))
            await i.followup.send('Transcript gespeichert. Ticket wird gelöscht.',ephemeral=True)
            await i.channel.delete(reason='VC Ticket geschlossen')

class Controls(discord.ui.View):
    def __init__(self): super().__init__(timeout=None)
    @discord.ui.button(label='Übernehmen',emoji='👤',style=discord.ButtonStyle.primary,custom_id='vc:claim')
    async def claim(self,i,b):
        async with lock:
            data=info(i.channel)
            if not data or not allowed(i,data[1]): return await i.response.send_message('Nicht berechtigt.',ephemeral=True)
            if data[2]: return await i.response.send_message(f'Bereits übernommen von <@{data[2]}>.',ephemeral=True)
            await i.response.defer(ephemeral=True)
            await i.channel.edit(topic=f'VC:{data[0]}:{data[1]}:{i.user.id}')
            await i.channel.send(f'👤 Ticket übernommen von {i.user.mention}.')
            await i.followup.send('Übernommen.',ephemeral=True)
    @discord.ui.button(label='Schließen',emoji='🔒',style=discord.ButtonStyle.danger,custom_id='vc:close')
    async def close(self,i,b):
        data=info(i.channel)
        if not data or not allowed(i,data[1]): return await i.response.send_message('Nur zuständige Mitarbeiter können schließen.',ephemeral=True)
        await i.response.send_message('Ticket archivieren und löschen?',view=Confirm(i.user.id),ephemeral=True)

class Bot(commands.Bot):
    async def setup_hook(self):
        self.add_view(Panel()); self.add_view(Controls()); await self.tree.sync(guild=GUILD)

bot=Bot(command_prefix='!',intents=intents)
@bot.tree.command(name='ticketpanel',description='Ticket-Panel in diesem Kanal veröffentlichen',guild=GUILD)
@app_commands.default_permissions(administrator=True)
@app_commands.checks.has_permissions(administrator=True)
async def ticketpanel(i:discord.Interaction):
    await i.response.defer(ephemeral=True)
    await logs(i.guild)
    await i.channel.send(embed=discord.Embed(title='🚑 VC Medical Department | Bürgerservice',description='📋 **Bewerbung** – Werde Teil unseres Teams.\n\n❓ **Fragen** – Wir helfen dir weiter.\n\n⚠️ **Beschwerden** – Vertraulich an die Direktion.\n\nBitte erstelle keine Tickets für akute Notfälle.',color=0xb91c1c),view=Panel())
    await i.followup.send('Panel erstellt.',ephemeral=True)

@bot.event
async def on_ready(): print(f'VC Ticket Bot online: {bot.user}',flush=True)

bot.run(os.environ['DISCORD_TOKEN'])
