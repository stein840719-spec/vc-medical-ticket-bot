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
intents.members = True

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

# Abmeldesystem (unabhängig vom bestehenden Ticketsystem)
from datetime import datetime
import logging

ABSENCE_ROLES = ROLES + ['06 - Notfallsanitäter', '07 - Rettungssanitäter', '08 - Auszubildender', '08 - Auszubildener']

def absence_member(i):
    return isinstance(i.user, discord.Member) and any(r.name in ABSENCE_ROLES for r in i.user.roles)

async def absence_channel(g):
    leaders = [r for r in g.roles if r.name in ROLES[:3]]
    if not leaders:
        raise RuntimeError('Keine Direktionsrollen gefunden')
    ow = {g.default_role: discord.PermissionOverwrite(view_channel=False),
          g.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, manage_channels=True)}
    ow.update({r: discord.PermissionOverwrite(view_channel=True, read_message_history=True, send_messages=True) for r in leaders})
    c = discord.utils.get(g.categories, name='🔒 ABMELDUNGSVERWALTUNG')
    if c is None:
        c = await g.create_category('🔒 ABMELDUNGSVERWALTUNG', overwrites=ow)
    else:
        await c.edit(overwrites=ow)
    ch = discord.utils.get(c.text_channels, name='abmeldungen-eingang')
    if ch is None:
        ch = await c.create_text_channel('abmeldungen-eingang', overwrites=ow)
    else:
        await ch.edit(overwrites=ow)
    return ch, leaders

class AbsenceModal(discord.ui.Modal, title='Abmeldung – VC Medical'):
    start = discord.ui.TextInput(label='Abwesend von', placeholder='TT.MM.JJJJ', min_length=10, max_length=10)
    end = discord.ui.TextInput(label='Abwesend bis', placeholder='TT.MM.JJJJ', min_length=10, max_length=10)
    reason = discord.ui.TextInput(label='Grund der Abmeldung', style=discord.TextStyle.paragraph, max_length=1000)

    async def on_submit(self, i):
        if not absence_member(i):
            return await i.response.send_message('Nur Mitarbeiter dürfen Abmeldungen einreichen.', ephemeral=True)
        try:
            dates = [self.start.value.strip(), self.end.value.strip()]
            if not all(re.fullmatch(r'\d{2}\.\d{2}\.\d{4}', d) for d in dates):
                raise ValueError()
            start, end = [datetime.strptime(d, '%d.%m.%Y').date() for d in dates]
            if end < start or not self.reason.value.strip():
                raise ValueError()
        except ValueError:
            return await i.response.send_message('Bitte gültige Daten im Format TT.MM.JJJJ eingeben. Das Enddatum darf nicht vor dem Startdatum liegen. Ein Grund ist erforderlich.', ephemeral=True)
        await i.response.defer(ephemeral=True, thinking=True)
        try:
            async with lock:
                ch, leaders = await absence_channel(i.guild)
                rank = next((name for name in ABSENCE_ROLES if any(r.name == name for r in i.user.roles)), 'Unbekannt')
                e = discord.Embed(title='📅 Neue dienstliche Abmeldung', color=0xb91c1c, timestamp=discord.utils.utcnow())
                e.add_field(name='Mitarbeiter', value=f'{i.user.mention} ({i.user.id})', inline=False)
                e.add_field(name='Dienstgrad', value=rank, inline=False)
                e.add_field(name='Von', value=start.strftime('%d.%m.%Y'))
                e.add_field(name='Bis (einschließlich)', value=end.strftime('%d.%m.%Y'))
                e.add_field(name='Grund', value=self.reason.value.strip(), inline=False)
                e.set_footer(text='VC Medical Department | Personalverwaltung')
                await ch.send(' '.join(r.mention for r in leaders), embed=e, allowed_mentions=discord.AllowedMentions(roles=leaders, users=False, everyone=False))
        except Exception:
            logging.exception('Abmeldung konnte nicht gespeichert werden')
            return await i.followup.send('Abmeldung konnte nicht gespeichert werden. Bitte kontaktiere die Direktion.', ephemeral=True)
        await i.followup.send('Deine Abmeldung wurde erfolgreich an die Direktion weitergeleitet.', ephemeral=True)

class AbsencePanel(discord.ui.View):
    def __init__(self): super().__init__(timeout=None)
    @discord.ui.button(label='ABMELDUNG einreichen', emoji='📅', style=discord.ButtonStyle.primary, custom_id='vc:absence:v1')
    async def submit_absence(self, i, b):
        if not absence_member(i):
            return await i.response.send_message('Nur Mitarbeiter der Ränge 01–08 dürfen Abmeldungen einreichen.', ephemeral=True)
        await i.response.send_modal(AbsenceModal())


class Bot(commands.Bot):
    async def setup_hook(self):
        self.add_view(ClockIn()); self.add_view(ClockOut()); self.add_view(ClockTimes()); self.add_view(Panel()); self.add_view(Controls()); self.add_view(AbsencePanel()); await self.tree.sync(guild=GUILD); await self.tree.sync(guild=discord.Object(id=FREAKY_GUILD_ID))

bot=Bot(command_prefix='!',intents=intents)
@bot.tree.command(name='ticketpanel',description='Ticket-Panel in diesem Kanal veröffentlichen',guild=GUILD)
@app_commands.default_permissions(administrator=True)
@app_commands.checks.has_permissions(administrator=True)
async def ticketpanel(i:discord.Interaction):
    await i.response.defer(ephemeral=True)
    await logs(i.guild)
    await i.channel.send(embed=discord.Embed(title='🚑 VC Medical Department | Bürgerservice',description='📋 **Bewerbung** – Werde Teil unseres Teams.\n\n❓ **Fragen** – Wir helfen dir weiter.\n\n⚠️ **Beschwerden** – Vertraulich an die Direktion.\n\nBitte erstelle keine Tickets für akute Notfälle.',color=0xb91c1c),view=Panel())
    await i.followup.send('Panel erstellt.',ephemeral=True)

@bot.tree.command(name='abmeldungpanel', description='Abmelde-Panel in diesem Kanal veröffentlichen', guild=GUILD)
@app_commands.default_permissions(administrator=True)
@app_commands.checks.has_permissions(administrator=True)
async def abmeldungpanel(i: discord.Interaction):
    await i.response.defer(ephemeral=True)
    try:
        async with lock:
            await absence_channel(i.guild)
        await i.channel.send(embed=discord.Embed(title='📅 Dienstliche Abmeldung | VC Medical Department', description='Solltest du für einen bestimmten Zeitraum nicht am Dienstbetrieb teilnehmen können, reiche hier deine Abmeldung ein.\n\nDeine Abmeldung wird vertraulich an die Direktion weitergeleitet.', color=0xb91c1c), view=AbsencePanel())
    except Exception:
        logging.exception('Abmelde-Panel konnte nicht eingerichtet werden')
        return await i.followup.send('Einrichtung fehlgeschlagen. Bitte Bot-Berechtigungen und Direktionsrollen prüfen.', ephemeral=True)
    await i.followup.send('Abmelde-Panel erstellt.', ephemeral=True)

@bot.event
async def on_ready(): print(f'VC Ticket Bot online: {bot.user}',flush=True)

# Automatische Begrüßung (unabhängig von Tickets und Abmeldungen)
@bot.event
async def on_member_join(member):
    if member.guild.id == FREAKY_GUILD_ID:
        if not member.bot:
            await freaky_welcome(member)
        return
    if member.guild.id != GUILD.id or member.bot:
        return
    # Automatische Bürgerrolle für neue Mitglieder
    citizen_role = discord.utils.get(member.guild.roles, name='VC Bürger')
    if citizen_role is None:
        logging.warning('Rolle VC Bürger nicht gefunden.')
    else:
        try:
            await member.add_roles(citizen_role, reason='Automatische Bürgerrolle beim Serverbeitritt')
        except discord.HTTPException:
            logging.exception('Rolle VC Bürger konnte nicht vergeben werden')
    channel_id = os.getenv('WELCOME_CHANNEL_ID', '').strip()
    if channel_id:
        channel = member.guild.get_channel(int(channel_id)) if channel_id.isdecimal() else None
    else:
        channel = discord.utils.get(member.guild.text_channels, name='willkommen')
        if channel is None:
            matches = [ch for ch in member.guild.text_channels if ch.name.lower().endswith(('・willkommen', '┃willkommen', '│willkommen', '-willkommen', '｜willkommen'))]
            channel = matches[0] if len(matches) == 1 else None
    if not isinstance(channel, discord.TextChannel):
        logging.warning('Willkommenskanal nicht eindeutig gefunden. WELCOME_CHANNEL_ID setzen.')
        return
    embed = discord.Embed(
        title='🚑 Herzlich willkommen!',
        description=f'Hallo {member.mention} 👋\n\nWillkommen auf dem Discord vom **Vice City Medical Department**.\n\nSchön, dass Du da bist! ❤️\n\n━━━━━━━━━━━━━━━━━━━\n**Retten • Helfen • Leben schützen**',
        color=0xb91c1c,
        timestamp=discord.utils.utcnow(),
    )
    embed.set_thumbnail(url=member.display_avatar.url)
    embed.set_footer(text='Vice City Medical Department | Willkommen')
    image_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'willkommen.webp')
    try:
        with open(image_path, 'rb') as image_file:
            embed.set_image(url='attachment://willkommen.webp')
            await channel.send(content=member.mention, embed=embed,
                               file=discord.File(image_file, filename='willkommen.webp'),
                               allowed_mentions=discord.AllowedMentions(users=[member], roles=False, everyone=False))
    except (OSError, discord.HTTPException):
        logging.exception('Willkommensnachricht konnte nicht gesendet werden')

# Serverstatistik – eigenständige Erweiterung
from discord.ext import tasks

STATS_CATEGORY = '📊 SERVER STATISTIK'
stats_lock = asyncio.Lock()

async def update_stats(g, invite=None):
    async with stats_lock:
        c = discord.utils.get(g.categories, name=STATS_CATEGORY)
        ow = {g.default_role: discord.PermissionOverwrite(view_channel=True, connect=False),
              g.me: discord.PermissionOverwrite(view_channel=True, manage_channels=True, connect=False)}
        if c is None:
            if invite is None:
                return
            c = await g.create_category(STATS_CATEGORY, overwrites=ow, position=0)
        if not g.chunked:
            await g.chunk(cache=True)
        humans = [m for m in g.members if not m.bot]
        counts = [
            ('🚑 Mitarbeiter:', sum(any(r.name in ABSENCE_ROLES for r in m.roles) for m in humans)),
            ('🤖 Bots:', sum(m.bot for m in g.members)),
            ('👥 Einwohner:', sum(any(r.name == 'VC Bürger' for r in m.roles) for m in humans)),
            ('🎫 Offene Tickets:', sum(info(ch) is not None for ch in g.text_channels)),
        ]
        entries = [(prefix, f'{prefix} {n}') for prefix, n in counts]
        entries.insert(3, ('🌐 ', f'🌐 {invite}' if invite else None))
        for prefix, name in entries:
            ch = next((v for v in c.voice_channels if v.name.startswith(prefix)), None)
            if name is None:
                continue
            if ch is None:
                await c.create_voice_channel(name, overwrites=ow)
            elif ch.name != name:
                await ch.edit(name=name, reason='VC Serverstatistik')

@tasks.loop(minutes=10)
async def stats_loop():
    g = bot.get_guild(GUILD.id)
    if g is not None:
        try:
            await update_stats(g)
        except Exception:
            logging.exception('Serverstatistik konnte nicht aktualisiert werden')

@stats_loop.before_loop
async def before_stats_loop():
    await bot.wait_until_ready()

@bot.listen('on_ready')
async def start_stats_loop():
    if not stats_loop.is_running():
        stats_loop.start()

@bot.tree.command(name='statspanel', description='Serverstatistik einrichten oder Einladungslink ändern', guild=GUILD)
@app_commands.default_permissions(administrator=True)
@app_commands.checks.has_permissions(administrator=True)
@app_commands.describe(url='Dauerhafter Discord-Einladungslink, z. B. https://discord.gg/ABC123')
async def statspanel(i: discord.Interaction, url: str):
    match = re.fullmatch(r'(?:https?://)?(?:discord\.gg/|discord(?:app)?\.com/invite/)([A-Za-z0-9-]{1,64})/?', url.strip(), re.IGNORECASE)
    if not match:
        return await i.response.send_message('Bitte einen gültigen Discord-Einladungslink eingeben.', ephemeral=True)
    await i.response.defer(ephemeral=True, thinking=True)
    try:
        invite = await bot.fetch_invite(match.group(1))
        if invite.guild is None or invite.guild.id != i.guild.id:
            return await i.followup.send('Der Einladungslink gehört nicht zu diesem Server.', ephemeral=True)
        await update_stats(i.guild, 'discord.gg/' + match.group(1))
    except Exception:
        logging.exception('Serverstatistik konnte nicht eingerichtet werden')
        return await i.followup.send('Einrichtung fehlgeschlagen. Bitte Einladungslink und Bot-Berechtigungen prüfen.', ephemeral=True)
    await i.followup.send('Serverstatistik eingerichtet. Aktualisierung alle 10 Minuten.', ephemeral=True)

# Stempeluhr – separate Erweiterung
import sqlite3
from datetime import timezone
from zoneinfo import ZoneInfo

CLOCK_DB = os.getenv('CLOCK_DB_PATH', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'dienstzeiten.sqlite3'))
clock_lock = asyncio.Lock()
BERLIN = ZoneInfo('Europe/Berlin')

def clock_db():
    db = sqlite3.connect(CLOCK_DB)
    db.execute('CREATE TABLE IF NOT EXISTS shifts (id INTEGER PRIMARY KEY, guild INTEGER, member INTEGER, start INTEGER NOT NULL, end INTEGER)')
    db.execute('CREATE UNIQUE INDEX IF NOT EXISTS one_open_shift ON shifts(guild, member) WHERE end IS NULL')
    return db

def clock_rows(g, u):
    from contextlib import closing
    with closing(clock_db()) as db:
        return db.execute('SELECT start,end FROM shifts WHERE guild=? AND member=? ORDER BY start DESC,id DESC',(g,u)).fetchall()

def clock_stamp(g,u,starting,now):
    from contextlib import closing
    with closing(clock_db()) as db, db:
        if starting:
            db.execute('INSERT INTO shifts(guild,member,start) VALUES(?,?,?)',(g,u,now))
        else:
            db.execute('UPDATE shifts SET end=? WHERE guild=? AND member=? AND end IS NULL',(now,g,u))

def clock_format(t):
    return datetime.fromtimestamp(t,timezone.utc).astimezone(BERLIN).strftime('%d.%m.%Y, %H:%M Uhr')

def clock_duration(seconds):
    minutes=max(0,seconds)//60
    return f'{minutes//60} Std. {minutes%60:02d} Min.'

def clock_roles(g):
    return tuple(discord.utils.get(g.roles,name=n) for n in ('IM DIENST','AUSSER DIENST'))

async def clock_action(i, action):
    if not absence_member(i):
        return await i.response.send_message('Nur Mitarbeiter der Ränge 01–08 dürfen die Stempeluhr nutzen.',ephemeral=True)
    await i.response.defer(ephemeral=True,thinking=True)
    async with clock_lock:
        try:
            rows=clock_rows(i.guild.id,i.user.id)
            now=int(discord.utils.utcnow().timestamp())
            active=next((s for s,e in rows if e is None),None)
            if action=='times':
                total=sum(max(0,(e if e is not None else now)-s) for s,e in rows)
                embed=discord.Embed(title='📊 Deine Dienstzeiten',description=f'**Mitarbeiter:** {i.user.mention}\n**Status:** '+('🟢 Im Dienst' if active is not None else '🔴 Außer Dienst'),color=0xb91c1c)
                lines=[]
                for s,e in rows:
                    lines.append(f'{clock_format(s)} – {clock_format(e) if e is not None else "läuft"} | {clock_duration((e if e is not None else now)-s)}')
                for line in lines[:15]:
                    embed.add_field(name='Dienstzeit',value=line,inline=False)
                embed.add_field(name='Gesamtzeit (alle Dienste)',value=clock_duration(total),inline=False)
                embed.set_footer(text='VC Medical Department | Zeiterfassung • Europe/Berlin')
                kwargs={}
                if len(lines)>15:
                    kwargs['file']=discord.File(io.BytesIO(('\n'.join(lines)+'\n\nGesamtzeit: '+clock_duration(total)).encode('utf-8')),filename='dienstzeiten.txt')
                return await i.followup.send(embed=embed,ephemeral=True,**kwargs)
            starting=action=='in'
            if starting == (active is not None):
                return await i.followup.send('Du bist bereits im Dienst.' if starting else 'Du bist nicht eingestempelt.',ephemeral=True)
            on,off=clock_roles(i.guild)
            if not on or not off or not i.guild.me.guild_permissions.manage_roles or any(r.managed or r>=i.guild.me.top_role for r in (on,off)):
                return await i.followup.send('Dienstrollen fehlen oder der Bot darf sie nicht verwalten. Bitte die Direktion kontaktieren.',ephemeral=True)
            target,other=(on,off) if starting else (off,on)
            old=set(r.id for r in i.user.roles)
            try:
                await i.user.add_roles(target,reason='VC Stempeluhr')
                await i.user.remove_roles(other,reason='VC Stempeluhr')
                clock_stamp(i.guild.id,i.user.id,starting,now)
            except Exception:
                for r in (on,off):
                    try:
                        if r.id in old: await i.user.add_roles(r,reason='Stempeluhr Rollback')
                        else: await i.user.remove_roles(r,reason='Stempeluhr Rollback')
                    except discord.HTTPException: logging.exception('Dienstrollen Rollback fehlgeschlagen')
                raise
            embed=discord.Embed(title='🟢 Eingestempelt' if starting else '🔴 Ausgestempelt',color=0x2ecc71 if starting else 0xe74c3c)
            embed.add_field(name='Dienstbeginn',value=clock_format(now if starting else active),inline=False)
            if not starting:
                embed.add_field(name='Dienstende',value=clock_format(now),inline=False)
                embed.add_field(name='Dienstzeit',value=clock_duration(now-active),inline=False)
            await i.followup.send(embed=embed,ephemeral=True)
        except Exception:
            logging.exception('Stempeluhr Fehler')
            await i.followup.send('Stempeluhr konnte nicht ausgeführt werden. Bitte die Direktion kontaktieren.',ephemeral=True)

class ClockIn(discord.ui.View):
    def __init__(self): super().__init__(timeout=None)
    @discord.ui.button(label='EINSTEMPELN',emoji='🟢',style=discord.ButtonStyle.success,custom_id='vc:clock:in')
    async def stamp(self,i,b): await clock_action(i,'in')
class ClockOut(discord.ui.View):
    def __init__(self): super().__init__(timeout=None)
    @discord.ui.button(label='AUSSTEMPELN',emoji='🔴',style=discord.ButtonStyle.danger,custom_id='vc:clock:out')
    async def stamp(self,i,b): await clock_action(i,'out')
class ClockTimes(discord.ui.View):
    def __init__(self): super().__init__(timeout=None)
    @discord.ui.button(label='MEINE ZEITEN',emoji='📊',style=discord.ButtonStyle.primary,custom_id='vc:clock:times')
    async def stamp(self,i,b): await clock_action(i,'times')

@bot.tree.command(name='stempeluhrpanel',description='Drei Stempeluhr-Panels veröffentlichen',guild=GUILD)
@app_commands.default_permissions(administrator=True)
@app_commands.checks.has_permissions(administrator=True)
async def stempeluhrpanel(i:discord.Interaction):
    await i.response.defer(ephemeral=True,thinking=True)
    specs=[('dienstanmeldung','🟢 Dienstanmeldung','Melde Dich zum Dienst an. Deine Dienstzeit beginnt mit dem Einstempeln.',0x2ecc71,ClockIn),('dienstabmeldung','🔴 Dienstabmeldung','Melde Dich nach Deinem Dienst ab. Deine Dienstzeit wird gespeichert.',0xe74c3c,ClockOut),('stempeluhr-zeiten','📊 Persönliche Dienstzeiten','Hier kannst Du Deine geleisteten Dienststunden privat einsehen.',0xb91c1c,ClockTimes)]
    channels=[]
    for name,*_ in specs:
        matches=[ch for ch in i.guild.text_channels if ch.name==name or any(ch.name.endswith(sep+name) for sep in ('・','┃','│','-','｜'))]
        if len(matches)!=1:
            return await i.followup.send(f'Kanal {name} fehlt oder ist nicht eindeutig.',ephemeral=True)
        channels.append(matches[0])
    try:
        for name,color in [('IM DIENST',0x2ecc71),('AUSSER DIENST',0xe74c3c)]:
            if discord.utils.get(i.guild.roles,name=name) is None:
                await i.guild.create_role(name=name,color=discord.Colour(color),reason='VC Stempeluhr')
        for ch,(_,title,desc,color,view) in zip(channels,specs):
            embed=discord.Embed(title=title,description='**Vice City Medical Department**\n\n'+desc,color=color)
            embed.set_footer(text='VC Medical Department | Zeiterfassung')
            await ch.send(embed=embed,view=view())
    except Exception:
        logging.exception('Stempeluhr Panel Fehler')
        return await i.followup.send('Einrichtung fehlgeschlagen oder nur teilweise abgeschlossen. Berechtigungen prüfen.',ephemeral=True)
    await i.followup.send('Stempeluhr-Panels erstellt. Bitte Rollenreihenfolge prüfen.',ephemeral=True)

# FreakyComedy – separate Serverkonfiguration
FREAKY_GUILD_ID = 1581804942694424587
FREAKY_CHANNEL_ID = 1581806098510512311
FREAKY_ROLE_ID = 1581806069171355659
FREAKY_INVITE = 'discord.gg/HGzGEcC9cr'

async def freaky_welcome(member):
    role = member.guild.get_role(FREAKY_ROLE_ID)
    if role is None:
        logging.warning('FreakyComedy: automatische Rolle fehlt')
    else:
        try:
            await member.add_roles(role, reason='FreakyComedy: automatische Rolle')
        except discord.HTTPException:
            logging.exception('FreakyComedy: Rollenvergabe fehlgeschlagen')
    channel = member.guild.get_channel(FREAKY_CHANNEL_ID)
    if not isinstance(channel, discord.TextChannel):
        logging.warning('FreakyComedy: Willkommenskanal fehlt')
        return
    embed = discord.Embed(title='🎉 Willkommen bei FreakyComedy!',
        description=f'Hallo {member.mention}, willkommen bei **FreakyComedy**, fühl Dich wohl und vor allem hab Spaß !\n\nBei Fragen wende Dich gerne an **Freaky** oder an das **Team Freaky**',
        color=0x9b30ff, timestamp=discord.utils.utcnow())
    embed.set_thumbnail(url=member.display_avatar.url)
    embed.set_footer(text='FreakyComedy | Willkommen')
    mentions = discord.AllowedMentions(users=[member], roles=False, everyone=False)
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'freaky_willkommen.png')
    try:
        if os.path.isfile(path):
            embed.set_image(url='attachment://freaky_willkommen.png')
            await channel.send(content=member.mention, embed=embed, file=discord.File(path), allowed_mentions=mentions)
        else:
            logging.warning('FreakyComedy: Willkommensbild fehlt')
            await channel.send(content=member.mention, embed=embed, allowed_mentions=mentions)
    except discord.HTTPException:
        logging.exception('FreakyComedy: Begrüßung fehlgeschlagen')

@tasks.loop(minutes=10)
async def freaky_stats_loop():
    g = bot.get_guild(FREAKY_GUILD_ID)
    if g is None or g.unavailable:
        return
    try:
        if not g.chunked:
            await g.chunk(cache=True)
        count = sum(not m.bot for m in g.members)
        ow = {g.default_role: discord.PermissionOverwrite(view_channel=True, connect=False),
              g.me: discord.PermissionOverwrite(view_channel=True, manage_channels=True, connect=False)}
        c = discord.utils.get(g.categories, name=STATS_CATEGORY)
        if c is None:
            c = await g.create_category(STATS_CATEGORY, overwrites=ow, position=0)
        for prefix, name in [('👥 Mitglieder:', f'👥 Mitglieder: {count}'), ('🌐 ', f'🌐 {FREAKY_INVITE}')]:
            ch = next((v for v in c.voice_channels if v.name.startswith(prefix)), None)
            if ch is None:
                await c.create_voice_channel(name, overwrites=ow)
            elif ch.name != name:
                await ch.edit(name=name, reason='FreakyComedy Serverstatistik')
    except Exception:
        logging.exception('FreakyComedy: Statistik fehlgeschlagen')

@freaky_stats_loop.before_loop
async def before_freaky_stats():
    await bot.wait_until_ready()

@bot.listen('on_ready')
async def start_freaky_stats():
    if not freaky_stats_loop.is_running():
        freaky_stats_loop.start()

# Administrator-Werkzeug für beide Server
class WriteMessage(discord.ui.Modal, title='Bot-Nachricht verfassen'):
    heading = discord.ui.TextInput(label='Überschrift (optional)', required=False, max_length=256)
    body = discord.ui.TextInput(label='Nachricht', style=discord.TextStyle.paragraph, max_length=4000)

    def __init__(self, channel, styled):
        super().__init__()
        self.target = channel
        self.styled = styled

    async def on_submit(self, i: discord.Interaction):
        if not i.guild or i.guild.id != self.target.guild.id or not i.user.guild_permissions.administrator:
            return await i.response.send_message('Keine Berechtigung.', ephemeral=True)
        await i.response.defer(ephemeral=True, thinking=True)
        try:
            mentions = discord.AllowedMentions.none()
            if self.styled:
                color = 0x9b30ff if i.guild.id == FREAKY_GUILD_ID else 0xb91c1c
                embed = discord.Embed(title=self.heading.value or None, description=self.body.value, color=color)
                embed.set_footer(text=i.guild.name)
                msg = await self.target.send(embed=embed, allowed_mentions=mentions)
            else:
                content = (f'**{self.heading.value}**\n\n' if self.heading.value else '') + self.body.value
                if len(content) > 2000:
                    return await i.followup.send('Normaler Text darf insgesamt höchstens 2000 Zeichen enthalten. Bitte nutze die Embed-Option.', ephemeral=True)
                msg = await self.target.send(content, allowed_mentions=mentions)
            await i.followup.send(f'Nachricht veröffentlicht: {msg.jump_url}', ephemeral=True)
        except discord.HTTPException:
            logging.exception('Bot-Nachricht fehlgeschlagen')
            await i.followup.send('Nachricht konnte nicht gesendet werden. Bitte Kanalberechtigungen prüfen.', ephemeral=True)

@bot.tree.command(name='schreiben', description='Eine Nachricht als Bot veröffentlichen', guilds=[GUILD, discord.Object(id=FREAKY_GUILD_ID)])
@app_commands.default_permissions(administrator=True)
@app_commands.checks.has_permissions(administrator=True)
@app_commands.describe(kanal='Zielkanal', embed='Schöne Infobox statt normalem Text (Standard: Ja)')
async def schreiben(i: discord.Interaction, kanal: discord.TextChannel, embed: bool = True):
    if not i.guild or kanal.guild.id != i.guild.id:
        return await i.response.send_message('Ungültiger Zielkanal.', ephemeral=True)
    await i.response.send_modal(WriteMessage(kanal, embed))

# TikTok notifications – FreakyComedy only
import sys
import json
import time
from contextlib import closing

TT_USER = 'freakycomedy'
TT_VIDEO_CHANNEL = 1581806133989871627
TT_LIVE_CHANNEL = 1581806140973514783
TT_PROFILE = f'https://www.tiktok.com/@{TT_USER}'
TT_DB = os.getenv('TIKTOK_DB_PATH', CLOCK_DB)

def tt_db():
    db = sqlite3.connect(TT_DB)
    db.execute('CREATE TABLE IF NOT EXISTS tiktok_state (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
    return db

def tt_get(key):
    with closing(tt_db()) as db:
        row = db.execute('SELECT value FROM tiktok_state WHERE key=?', (key,)).fetchone()
        return row[0] if row else None

def tt_set(key, value):
    with closing(tt_db()) as db, db:
        db.execute('INSERT OR REPLACE INTO tiktok_state VALUES (?,?)', (key, str(value)))

async def tt_send(channel_id, title, description, url, label, color, thumbnail=None):
    guild = bot.get_guild(FREAKY_GUILD_ID)
    if guild is None:
        raise RuntimeError('FreakyComedy nicht verfügbar')
    channel = guild.get_channel(channel_id)
    if not isinstance(channel, discord.TextChannel):
        raise RuntimeError(f'TikTok-Kanal {channel_id} fehlt')
    embed = discord.Embed(title=title, description=description, url=url, color=color, timestamp=datetime.now(timezone.utc))
    embed.set_footer(text='Freakys Bot | TikTok')
    if thumbnail and thumbnail.startswith('https://'):
        embed.set_image(url=thumbnail)
    view = discord.ui.View()
    view.add_item(discord.ui.Button(label=label, url=url))
    await channel.send('@everyone', embed=embed, view=view, allowed_mentions=discord.AllowedMentions(everyone=True, users=False, roles=False))

@tasks.loop(minutes=5)
async def tt_video_loop():
    if bot.get_guild(FREAKY_GUILD_ID) is None:
        return
    try:
        proc = await asyncio.create_subprocess_exec(sys.executable, '-m', 'yt_dlp', '--ignore-config', '--flat-playlist', '--playlist-end', '30', '--skip-download', '--dump-single-json', TT_PROFILE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        try:
            out, err = await asyncio.wait_for(proc.communicate(), timeout=90)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.communicate()
            raise
        if proc.returncode:
            raise RuntimeError(err.decode(errors='replace')[-1000:])
        entries = json.loads(out).get('entries') or []
        videos = {str(e['id']): e for e in entries if isinstance(e, dict) and str(e.get('id','')).isdigit()}
        if not videos:
            raise RuntimeError('Keine Video-IDs abrufbar; Ausgangsstand bleibt unverändert')
        baseline = tt_get('video_baseline')
        if baseline is None:
            for vid in videos:
                tt_set('video:'+vid, 'seen')
            tt_set('video_baseline', int(time.time()))
            return
        for vid, entry in sorted(videos.items(), key=lambda item: int(item[0])):
            if tt_get('video:'+vid):
                continue
            # TikTok video IDs encode creation time in their upper 32 bits.
            if (int(vid) >> 32) < int(baseline):
                tt_set('video:'+vid, 'old')
                continue
            url = f'{TT_PROFILE}/video/{vid}'
            await tt_send(TT_VIDEO_CHANNEL, '🎬 NEUES TIKTOK-VIDEO!', '🔥 **@freakycomedy** hat ein neues Video veröffentlicht!\n\nSchaut vorbei und habt Spaß!', url, '▶ Video anschauen', 0xfe2c55, entry.get('thumbnail'))
            tt_set('video:'+vid, 'sent')
    except Exception:
        logging.exception('TikTok Video-Abfrage fehlgeschlagen')

@tasks.loop(seconds=60)
async def tt_live_loop():
    if bot.get_guild(FREAKY_GUILD_ID) is None:
        return
    try:
        from TikTokLive import TikTokLiveClient
        client = TikTokLiveClient(unique_id='@'+TT_USER)
        live = await asyncio.wait_for(client.is_live(), timeout=40)
        if not isinstance(live, bool):
            raise RuntimeError('Unbekannter Live-Status')
        if live:
            if tt_get('live_active') != '1':
                await tt_send(TT_LIVE_CHANNEL, '🔴 FREAKY IST LIVE!', '🎉 **@freakycomedy** ist gerade auf TikTok live!\n\nKommt vorbei und seid dabei!', TT_PROFILE+'/live', '🔴 Jetzt live zuschauen', 0xfe2c55)
                tt_set('live_active', '1')
            tt_set('offline_checks', '0')
        else:
            checks = int(tt_get('offline_checks') or '0') + 1
            tt_set('offline_checks', min(checks, 2))
            if checks >= 2:
                tt_set('live_active', '0')
    except Exception:
        logging.exception('TikTok Live-Abfrage fehlgeschlagen')

@bot.listen('on_ready')
async def start_tiktok_notifications():
    if not tt_video_loop.is_running():
        tt_video_loop.start()
    if not tt_live_loop.is_running():
        tt_live_loop.start()

# --- FreakyComedy: I Love Mashup radio (v10) ---
import shutil
import sys

RADIO_CHANNEL_ID = 1581806160032301166
RADIO_STREAM = 'https://play.ilovemusic.de/ilm_ilovemashup/mp3-192/'
radio_enabled = True
radio_volume = 0.5
# Diagnose: 1 = Testton, 0 = normaler Radiosender.
RADIO_TEST_TONE = os.getenv("RADIO_TEST_TONE", "1") == "1"
radio_lock = asyncio.Lock()
radio_view_registered = False

def radio_ffmpeg():
    path = os.getenv('FFMPEG_PATH') or shutil.which('ffmpeg')
    if path:
        return path
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()

class RadioDiagnosticSource(discord.FFmpegOpusAudio):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.frames = 0

    def read(self):
        data = super().read()
        if data:
            self.frames += 1
            if self.frames in (1, 50) or self.frames % 500 == 0:
                print(f'Radio Diagnose: Opus frame={self.frames}, bytes={len(data)}', flush=True)
        else:
            print(f'Radio Diagnose: Opus Ende, frames={self.frames}', flush=True)
        return data

class RadioTraceVoiceClient(discord.VoiceClient):
    """Diagnostics for this radio connection only; never logs keys or payloads."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.trace_counts = dict(packets=0, udp_ok=0, udp_error=0, dave_ready=0, dave_not_ready=0)
        original_send = self._connection.send_packet

        def traced_send(packet):
            try:
                original_send(packet)
            except OSError as exc:
                self.trace_counts['udp_error'] += 1
                if self.trace_counts['udp_error'] in (1, 50, 500):
                    logging.warning('Radio TRACE UDP Fehler: %s errno=%s', type(exc).__name__, exc.errno)
                raise
            else:
                self.trace_counts['udp_ok'] += 1
        self._connection.send_packet = traced_send

    def _get_voice_packet(self, data):
        state = self._connection
        ready = bool(state.can_encrypt)
        self.trace_counts['packets'] += 1
        self.trace_counts['dave_ready' if ready else 'dave_not_ready'] += 1
        try:
            packet = super()._get_voice_packet(data)
        except Exception as exc:
            logging.error('Radio TRACE Verschluesselung Fehler: %s', type(exc).__name__)
            raise
        if self.trace_counts['packets'] in (1, 50, 500):
            print(f'Radio TRACE Paket: DAVE={state.dave_protocol_version}, bereit={ready}, opus_bytes={len(data)}, rtp_bytes={len(packet)}', flush=True)
        return packet

    def trace_status(self):
        state = self._connection
        session = state.dave_session
        voice = self.guild.me.voice
        print(f'Radio TRACE Status: DAVE={state.dave_protocol_version}, session={session is not None}, ready={getattr(session, "ready", None)}, can_encrypt={state.can_encrypt}, connected={self.is_connected()}, mute={getattr(voice, "mute", None)}, self_mute={getattr(voice, "self_mute", None)}, udp_port={state.voice_port}', flush=True)


async def radio_wait_dave(vc, timeout=30):
    """Wait for the negotiated DAVE session before creating an audio source."""
    deadline = asyncio.get_running_loop().time() + timeout
    previous = None
    while True:
        state = vc._connection
        session = state.dave_session
        status = (vc.is_connected(), state.dave_protocol_version,
                  session is not None, bool(getattr(session, 'ready', False)),
                  bool(state.can_encrypt))
        if status != previous:
            print(f'Radio DAVE WAIT: connected={status[0]}, version={status[1]}, session={status[2]}, ready={status[3]}, can_encrypt={status[4]}', flush=True)
            previous = status
        if status[0] and status[1] > 0 and status[3] and status[4]:
            print('Radio DAVE READY: Verschluesselung bereit.', flush=True)
            return True
        if asyncio.get_running_loop().time() >= deadline:
            logging.warning('Radio DAVE TIMEOUT: nach %s Sekunden nicht bereit.', timeout)
            return False
        await asyncio.sleep(0.5)


async def radio_ensure():
    async with radio_lock:
        if not radio_enabled or not bot.is_ready():
            return
        guild = bot.get_guild(FREAKY_GUILD_ID)
        if guild is None:
            return
        channel = guild.get_channel(RADIO_CHANNEL_ID)
        if not isinstance(channel, discord.VoiceChannel):
            raise RuntimeError('Radio: Die konfigurierte ID ist kein Sprachkanal auf FreakyComedy.')
        me = guild.me
        if me is None:
            return
        perms = channel.permissions_for(me)
        if not (perms.view_channel and perms.connect and perms.speak):
            logging.error('Radio: Kanal ansehen, Verbinden oder Sprechen fehlt.')
            return
        vc = guild.voice_client
        if vc and not vc.is_connected():
            # Discord kann sich selbst wieder verbinden; nicht sofort trennen.
            logging.warning('Radio: Sprachverbindung unterbrochen; warte auf Discord-Reconnect.')
            await asyncio.sleep(10)
            if not vc.is_connected():
                await vc.disconnect(force=True)
                vc = None
        if vc is None:
            vc = await channel.connect(timeout=30, reconnect=True, self_deaf=False, self_mute=False, cls=RadioTraceVoiceClient)
        elif vc.channel.id != channel.id:
            await vc.move_to(channel)
        state = me.voice
        if state and state.self_mute:
            logging.warning("Radio: Bot meldet Selbst-Stummschaltung; kein erneuter Voice-State-Handshake.")
        if state and state.mute:
            logging.warning('Radio: Bot ist serverseitig stummgeschaltet. Bitte in Discord aufheben.')
        if vc.is_playing() or vc.is_paused():
            return
        from importlib.metadata import version, PackageNotFoundError
        for package in ('discord.py', 'davey', 'PyNaCl'):
            try:
                print(f'Radio TRACE Paketversion: {package}={version(package)}', flush=True)
            except PackageNotFoundError:
                print(f'Radio TRACE Paketversion: {package}=unbekannt', flush=True)
        if isinstance(vc, RadioTraceVoiceClient):
            for key in vc.trace_counts:
                vc.trace_counts[key] = 0
            vc.trace_status()
        if not await radio_wait_dave(vc):
            if isinstance(vc, RadioTraceVoiceClient):
                vc.trace_status()
            logging.warning('Radio DAVE RECONNECT: Sprachverbindung wird getrennt; neuer Versuch beim naechsten Radio-Check.')
            await vc.disconnect(force=True)
            return
        if not radio_enabled:
            return
        print(f'Radio: Starte I Love Mashup; FFmpeg={radio_ffmpeg()}, Lautstaerke={radio_volume}', flush=True)
        if RADIO_TEST_TONE:
            print('Radio Diagnose: 440 Hz Testton, 12 Sekunden, leise.', flush=True)
            source = RadioDiagnosticSource('sine=frequency=440:sample_rate=48000:duration=12',
                executable=radio_ffmpeg(), before_options='-nostdin -hide_banner -loglevel warning -f lavfi -re',
                options=f'-vn -af volume={radio_volume} -frame_duration 20', bitrate=96, stderr=sys.stderr)
        else:
            source = RadioDiagnosticSource(RADIO_STREAM, executable=radio_ffmpeg(),
                before_options='-nostdin -hide_banner -loglevel info -rw_timeout 15000000 -reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5',
                options=f'-vn -af volume={radio_volume} -frame_duration 20', bitrate=96, stderr=sys.stderr)
        def finished(error):
            if isinstance(vc, RadioTraceVoiceClient):
                print(f'Radio TRACE Ergebnis: {vc.trace_counts}', flush=True)
                vc.trace_status()
            if error:
                logging.error('Radio-Wiedergabe beendet: %s', error)
            else:
                logging.warning('Radio: Audio beendet; Neustart beim naechsten Check, sofern aktiviert.')
        try:
            vc.play(source, after=finished)
            print(f'Radio: Discord-Audioplayer gestartet; Opus={source.is_opus()}, mode={getattr(vc, "mode", None)}', flush=True)
        except Exception:
            source.cleanup()
            raise

@tasks.loop(seconds=30)
async def radio_loop():
    try:
        await radio_ensure()
    except Exception:
        logging.exception('Radio: Start/Wiederverbindung fehlgeschlagen')

class RadioControls(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    async def interaction_check(self, i):
        if i.guild_id != FREAKY_GUILD_ID or not isinstance(i.user, discord.Member) or not i.user.guild_permissions.administrator:
            await i.response.send_message('Nur Administratoren von FreakyComedy dürfen das Radio steuern.', ephemeral=True)
            return False
        return True

    @discord.ui.button(label='Starten', emoji='▶️', style=discord.ButtonStyle.success, custom_id='freaky:radio:start')
    async def start(self, i, button):
        global radio_enabled
        await i.response.defer(ephemeral=True)
        radio_enabled = True
        try:
            await radio_ensure()
            await i.followup.send('📻 Radio aktiviert.', ephemeral=True)
        except Exception:
            logging.exception('Radio: manueller Start fehlgeschlagen')
            await i.followup.send('Start fehlgeschlagen. Der Bot versucht es automatisch erneut. Bitte Logs prüfen.', ephemeral=True)

    @discord.ui.button(label='Stoppen', emoji='⏹️', style=discord.ButtonStyle.danger, custom_id='freaky:radio:stop')
    async def stop(self, i, button):
        global radio_enabled
        await i.response.defer(ephemeral=True)
        radio_enabled = False
        async with radio_lock:
            if i.guild.voice_client:
                await i.guild.voice_client.disconnect(force=True)
        await i.followup.send('Radio gestoppt. Nach einem Bot-Neustart startet es wieder automatisch.', ephemeral=True)

    async def change_volume(self, i, delta):
        global radio_volume
        await i.response.defer(ephemeral=True)
        async with radio_lock:
            radio_volume = round(max(0.0, min(1.0, radio_volume + delta)), 2)
            vc = i.guild.voice_client
            if vc and (vc.is_playing() or vc.is_paused()):
                vc.stop()
        await i.followup.send(f'🔊 Lautstärke: {radio_volume:.0%}. Gilt ab dem nächsten Audiostart.', ephemeral=True)

    @discord.ui.button(label='Leiser', emoji='🔉', custom_id='freaky:radio:down')
    async def down(self, i, button):
        await self.change_volume(i, -0.1)

    @discord.ui.button(label='Lauter', emoji='🔊', custom_id='freaky:radio:up')
    async def up(self, i, button):
        await self.change_volume(i, 0.1)

@bot.tree.command(name='radiopanel', description='Radio-Steuerung im Musikkanal veröffentlichen', guild=discord.Object(id=FREAKY_GUILD_ID))
@app_commands.default_permissions(administrator=True)
@app_commands.checks.has_permissions(administrator=True)
async def radiopanel(i: discord.Interaction):
    await i.response.defer(ephemeral=True)
    channel = i.guild.get_channel(RADIO_CHANNEL_ID)
    if not isinstance(channel, discord.VoiceChannel):
        return await i.followup.send('Der konfigurierte Sprachkanal fehlt.', ephemeral=True)
    embed = discord.Embed(title='🎧 Freakys Radio – I Love Mashup', description='📻 **I Love Mashup | 24/7**\n\nBetritt den Musikkanal und genieße das Radio.\nDie Steuerung ist ausschließlich für Administratoren verfügbar.', color=0x9b30ff)
    embed.set_footer(text='Freakys Bot | Radio & Musik')
    await channel.send(embed=embed, view=RadioControls())
    await i.followup.send('Radio-Panel veröffentlicht.', ephemeral=True)

@bot.listen('on_voice_state_update')
async def radio_voice_diagnostics(member, before, after):
    if bot.user is None or member.id != bot.user.id or member.guild.id != FREAKY_GUILD_ID:
        return
    print(f'Radio Voice: Kanal {getattr(before.channel, "id", None)} -> {getattr(after.channel, "id", None)}; mute={after.mute}, self_mute={after.self_mute}, deaf={after.deaf}, self_deaf={after.self_deaf}', flush=True)

@bot.listen('on_ready')
async def start_freaky_radio():
    global radio_view_registered
    if not radio_view_registered:
        bot.add_view(RadioControls())
        radio_view_registered = True
    if not radio_loop.is_running():
        radio_loop.start()

bot.run(os.environ['DISCORD_TOKEN'])
