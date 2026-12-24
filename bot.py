import os, asyncio, io, html, re
import discord
from discord.ext import commands
from discord import app_commands

GUILD = discord.Object(id=int(os.getenv('GUILD_ID','1579474334920216576')))
KINDS = {'bewerbung': ('📋 Bewerbung',8), 'fragen': ('❓ Fragen',8), 'beschwerde': ('⚠️ Beschwerde',3)}
ROLES = ['01 - Chief of Medic','02 - Deputy Chief of Medic','03 - Medical Director','04 - Personalleitung','05 - Ausbilder']
lock = asyncio.Lock()
intents = discord.Intents.default()
intents.message_content = True
intents.members = True
intents.voice_states = True

# Ticket permissions use stable Discord role IDs; other systems are unchanged.
TICKET_ROLE_IDS = (
    1579475523988357150, 1579475525104312370, 1579475526857261177,
    1584864930253901964, 1584865248983388223, 1584872017033699410,
    1584873217380720783, 1584871265330536498,
)

def staff(guild, kind):
    ids = TICKET_ROLE_IDS[:KINDS[kind][1]]
    return [r for r in guild.roles if r.id in ids]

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

async def create(i,kind,details,applicant_name=None):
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
        if kind != 'bewerbung':
            await ch.send(embed=discord.Embed(title=KINDS[kind][0],description=details,color=0xb91c1c),view=Controls())
        if kind == 'bewerbung':
            personnel = g.get_role(1583767596665274488)
            signature = '<@&1583767596665274488>'
            await ch.send(f'Guten Tag {i.user.mention},\n\n' + 'vielen Dank für Ihre Bewerbung und Ihr Interesse am Medical Department.\n\nFür die weitere Bearbeitung Ihrer Bewerbung benötigen wir folgende Unterlagen:\n\n• Foto Ihres Personalausweises\n• Foto Ihres Führerscheins\n• Führungszeugnis vom DOJ – PLZ 7248\n(Nicht älter als 48 Stunden)\n\nBitte reichen Sie die vollständigen Unterlagen innerhalb der nächsten 24 Stunden in diesem Ticket ein.\n\nBei Fragen stehen wir jederzeit zur Verfügung.\n\nMit freundlichen Grüßen' + f'\n{signature}', allowed_mentions=discord.AllowedMentions(users=[i.user], roles=[personnel] if personnel else False, everyone=False))
        elif kind == 'beschwerde':
            await ch.send(f'{i.user.mention}, ' + 'ihr Ticket wurde erfolgreich erstellt und wird von der zuständigen Stelle geprüft.\n\nBitte schildern Sie Ihr Anliegen möglichst detailliert. Teilen Sie uns mit, worauf sich Ihre Beschwerde oder Ihr Feedback bezieht, und geben Sie alle relevanten Informationen an, damit eine faire und transparente Bearbeitung gewährleistet werden kann.\n\nBitte fügen Sie, falls vorhanden, entsprechende Nachweise (z. B. Screenshots, Videos oder Zeugenangaben) hinzu.\n\nWir nehmen Ihr Anliegen ernst und bearbeiten es so schnell wie möglich.', allowed_mentions=discord.AllowedMentions(users=[i.user], roles=False, everyone=False))
        if kind == 'bewerbung':
            await ch.send(embed=discord.Embed(title=KINDS[kind][0],description=details,color=0xb91c1c),view=Controls(),allowed_mentions=discord.AllowedMentions.none())
        await i.followup.send(f'Dein Ticket: {ch.mention}',ephemeral=True)

class Application(discord.ui.Modal,title='Bewerbung – VC Medical'):
    name=discord.ui.TextInput(label='IC Vor- & Nachname',max_length=100)
    birth=discord.ui.TextInput(label='IC Geburtsdatum & Alter',max_length=100)
    phone=discord.ui.TextInput(label='IC Telefonnummer',max_length=100)
    async def on_submit(self,i):
        await create(i,'bewerbung', '\n\n'.join(f'**{x.label}**\n{x.value}' for x in self.children), applicant_name=self.name.value)

class Inquiry(discord.ui.Modal):
    details=discord.ui.TextInput(label='Dein Anliegen',style=discord.TextStyle.paragraph,max_length=2000)
    def __init__(self,kind):
        super().__init__(title=KINDS[kind][0]); self.kind=kind
    async def on_submit(self,i): await create(i,self.kind,self.details.value)

class Panel(discord.ui.View):
    def __init__(self, kind=None):
        super().__init__(timeout=None)
        if kind is not None:
            selected = {'bewerbung': 'vc:apply', 'fragen': 'vc:ask', 'beschwerde': 'vc:complaint'}[kind]
            for item in list(self.children):
                if item.custom_id != selected:
                    self.remove_item(item)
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
        self.add_view(ClockIn()); self.add_view(ClockOut()); self.add_view(ClockTimes()); self.add_view(Panel()); self.add_view(Controls()); self.add_view(AbsencePanel()); self.add_view(FreakyVerification()); self.add_view(MusicPanel()); await self.tree.sync(guild=GUILD); await self.tree.sync(guild=discord.Object(id=FREAKY_GUILD_ID))

bot=Bot(command_prefix='!',intents=intents)
@bot.tree.command(name='ticketpanel',description='Ticket-Panel in diesem Kanal veröffentlichen',guild=GUILD)
@app_commands.default_permissions(administrator=True)
@app_commands.checks.has_permissions(administrator=True)
async def ticketpanel(i:discord.Interaction):
    await i.response.defer(ephemeral=True)
    await logs(i.guild)
    await i.channel.send(embeds=[
        discord.Embed(title='🚑 VC Medical Department | Bürgerservice',color=0xb91c1c),
        discord.Embed(title='Karriere im Vice City Medical Department',description='Sie möchten Menschen helfen und Teil eines super Teams werden?\n\nDann starten Sie noch heute Ihre Karriere bei uns.\n\n**Voraussetzungen**\n\nFür eine Bewerbung müssen folgende Voraussetzungen erfüllt sein:\n\n- Mindestalter von 18 Jahren\n- Gültiger Personalausweis\n- Gültiger Führerschein (PKW und LKW)\n- 2 Wochen straffrei\n- Aktuelles Führungszeugnis vom DOJ\n\n**Ihre Aufgaben bei uns**\n\n- Versorgung unserer Patienten\n- Einsätze als Fahrer eines Rettungswagens\n- Zusammenarbeit mit anderen Behörden\n- Teilnahme an Prüfungen und Events\n\nWir wünschen viel Erfolg und freuen uns auf Ihre Bewerbung.\n\nDirektion Medical Department',color=0xb91c1c),
        discord.Embed(title='Beschwerden',description='Sie können hier eine Beschwerde einreichen.\nBitte schildern Sie Ihr Anliegen ausführlich und sachlich, damit eine faire Bearbeitung erfolgen kann.\n\n• Art des Anliegens: Beschwerde oder Feedback\n• Betroffene Person(en) / Abteilung (falls zutreffend)\n• Datum und Uhrzeit des Vorfalls\n• Ausführliche Schilderung des Sachverhalts\n• Zeugen oder vorhandene Nachweise\n\nJede Meldung hilft uns, unsere Abläufe zu verbessern und uns weiterzuentwickeln.\n\nIhr Vice City MD Team',color=0xb91c1c),
        discord.Embed(description='❓ **Fragen** – Wir helfen dir weiter.\n\nBitte erstelle keine Tickets für akute Notfälle.',color=0xb91c1c),
    ],view=Panel())
    await i.followup.send('Panel erstellt.',ephemeral=True)

@bot.tree.command(name='bewerbungpanel',description='Bewerbung-Panel in diesem Kanal veröffentlichen',guild=GUILD)
@app_commands.default_permissions(administrator=True)
@app_commands.checks.has_permissions(administrator=True)
async def bewerbungpanel(i:discord.Interaction):
    await i.response.defer(ephemeral=True)
    await logs(i.guild)
    await i.channel.send(embed=discord.Embed(title='Karriere im Vice City Medical Department',description='Sie möchten Menschen helfen und Teil eines super Teams werden?\n\nDann starten Sie noch heute Ihre Karriere bei uns.\n\n**Voraussetzungen**\n\nFür eine Bewerbung müssen folgende Voraussetzungen erfüllt sein:\n\n- Mindestalter von 18 Jahren\n- Gültiger Personalausweis\n- Gültiger Führerschein (PKW und LKW)\n- 2 Wochen straffrei\n- Aktuelles Führungszeugnis vom DOJ\n\n**Ihre Aufgaben bei uns**\n\n- Versorgung unserer Patienten\n- Einsätze als Fahrer eines Rettungswagens\n- Zusammenarbeit mit anderen Behörden\n- Teilnahme an Prüfungen und Events\n\nWir wünschen viel Erfolg und freuen uns auf Ihre Bewerbung.\n\nDirektion Medical Department',color=0xb91c1c),view=Panel('bewerbung'))
    await i.followup.send('Panel erstellt.',ephemeral=True)

@bot.tree.command(name='beschwerdepanel',description='Beschwerde-Panel in diesem Kanal veröffentlichen',guild=GUILD)
@app_commands.default_permissions(administrator=True)
@app_commands.checks.has_permissions(administrator=True)
async def beschwerdepanel(i:discord.Interaction):
    await i.response.defer(ephemeral=True)
    await logs(i.guild)
    await i.channel.send(embed=discord.Embed(title='Beschwerden',description='Sie können hier eine Beschwerde einreichen.\nBitte schildern Sie Ihr Anliegen ausführlich und sachlich, damit eine faire Bearbeitung erfolgen kann.\n\n• Art des Anliegens: Beschwerde oder Feedback\n• Betroffene Person(en) / Abteilung (falls zutreffend)\n• Datum und Uhrzeit des Vorfalls\n• Ausführliche Schilderung des Sachverhalts\n• Zeugen oder vorhandene Nachweise\n\nJede Meldung hilft uns, unsere Abläufe zu verbessern und uns weiterzuentwickeln.\n\nIhr Vice City MD Team',color=0xb91c1c),view=Panel('beschwerde'))
    await i.followup.send('Panel erstellt.',ephemeral=True)

@bot.tree.command(name='fragenpanel',description='Fragen-Panel in diesem Kanal veröffentlichen',guild=GUILD)
@app_commands.default_permissions(administrator=True)
@app_commands.checks.has_permissions(administrator=True)
async def fragenpanel(i:discord.Interaction):
    await i.response.defer(ephemeral=True)
    await logs(i.guild)
    await i.channel.send(embed=discord.Embed(description='❓ **Fragen** – Wir helfen dir weiter.\n\nBitte erstelle keine Tickets für akute Notfälle.',color=0xb91c1c),view=Panel('fragen'))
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
            await freaky_welcome_dm(member)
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
            ('🚑 Mitarbeiter:', sum(any(r.id == 1579656051240865883 for r in m.roles) for m in humans)),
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
FREAKY_CHANNEL_ID = 1583775951035310132
FREAKY_ROLE_ID = 1581806069171355659
FREAKY_INVITE = 'discord.gg/HGzGEcC9cr'

FREAKY_VERIFY_CHANNEL_ID = 1582280055969677372

class FreakyVerification(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label='Jetzt verifizieren', emoji='✅', style=discord.ButtonStyle.success, custom_id='freaky:verify:v1')
    async def verify(self, i: discord.Interaction, button: discord.ui.Button):
        if i.guild_id != FREAKY_GUILD_ID or i.channel_id != FREAKY_VERIFY_CHANNEL_ID or not isinstance(i.user, discord.Member) or i.user.bot:
            return await i.response.send_message('Diese Verifizierung ist hier nicht verfügbar.', ephemeral=True)
        await i.response.defer(ephemeral=True, thinking=True)
        role = i.guild.get_role(FREAKY_ROLE_ID)
        if role is None:
            return await i.followup.send('Die Rolle Freaky Fan fehlt. Bitte wende dich an Team Freaky.', ephemeral=True)
        if role in i.user.roles:
            return await i.followup.send('Du bist bereits verifiziert! 🎉', ephemeral=True)
        try:
            await i.user.add_roles(role, reason='FreakyComedy: Verifizierung per Button')
        except discord.HTTPException:
            logging.exception('FreakyComedy: Verifizierung fehlgeschlagen')
            return await i.followup.send('Die Verifizierung ist fehlgeschlagen. Bitte wende dich an Team Freaky.', ephemeral=True)
        await i.followup.send('🎉 Du bist jetzt verifiziert und hast die Rolle Freaky Fan erhalten. Viel Spaß!', ephemeral=True)

@bot.tree.command(name='verifizierungpanel', description='Verifizierungspanel für FreakyComedy veröffentlichen', guild=discord.Object(id=FREAKY_GUILD_ID))
@app_commands.default_permissions(administrator=True)
@app_commands.checks.has_permissions(administrator=True)
async def verifizierungpanel(i: discord.Interaction):
    await i.response.defer(ephemeral=True)
    channel = i.guild.get_channel(FREAKY_VERIFY_CHANNEL_ID)
    if not isinstance(channel, discord.TextChannel):
        return await i.followup.send('Verifizierungskanal nicht gefunden.', ephemeral=True)
    embed = discord.Embed(title='🔐 FreakyComedy | Verifizierung', description='Herzlich willkommen bei **FreakyComedy!** 🤪\n\nUm Teil unserer Community zu werden, verifiziere dich bitte über den untenstehenden Button.\n\nAnschließend erhältst du die Rolle **Freaky Fan**.\n\nViel Spaß in unserer Community!', color=0x9b30ff)
    embed.set_footer(text='FreakyComedy | Verifizierungssystem')
    try:
        await channel.send(embed=embed, view=FreakyVerification())
    except discord.HTTPException:
        logging.exception('FreakyComedy: Verifizierungspanel fehlgeschlagen')
        return await i.followup.send('Panel konnte nicht veröffentlicht werden. Bitte Kanalberechtigungen prüfen.', ephemeral=True)
    await i.followup.send(f'Verifizierungspanel in {channel.mention} veröffentlicht.', ephemeral=True)

async def freaky_welcome_dm(member):
    embed = discord.Embed(
        title='💜 Herzlich willkommen bei FreakyComedy!',
        description=(
            'Hey, schön, dass Du bei mir auf dem Server gelandet bist! 🥳\n\n'
            'Damit Du Zugriff auf alle für Dich vorgesehenen Community-Channel bekommst, musst Du Dich nur kurz verifizieren.\n\n'
            '**🔐 So einfach geht’s:**\n\n'
            f'1. Gehe in den Channel <#{FREAKY_VERIFY_CHANNEL_ID}>.\n'
            '2. Drücke auf den grünen Button **„JETZT VERIFIZIEREN“**.\n'
            '3. Fertig! Du erhältst automatisch Deine Rolle **Freaky Fan**. 🎉\n\n'
            'Jetzt steht Deinem Spaß in unserer Community nichts mehr im Wege!\n\n'
            'Ich wünsche Dir ganz viel Spaß, jede Menge Lacher und eine tolle Zeit bei uns! 😂\n\n'
            'Bis bald! 👋\n\n**Dein Freaky (Chris)** 💜'
        ), color=0x9b30ff)
    embed.set_footer(text='🤪 FreakyComedy • Gemeinsam lachen verbindet!')
    view = discord.ui.View()
    view.add_item(discord.ui.Button(label='Zum Verifizierungskanal', emoji='🔐',
        url=f'https://discord.com/channels/{FREAKY_GUILD_ID}/{FREAKY_VERIFY_CHANNEL_ID}'))
    try:
        await member.send(embed=embed, view=view)
    except discord.Forbidden:
        logging.info('FreakyComedy: Privatnachricht nicht möglich für Mitglied %s', member.id)
    except discord.HTTPException:
        logging.exception('FreakyComedy: Private Begrüßung fehlgeschlagen')

async def freaky_welcome(member):
    channel = member.guild.get_channel(FREAKY_CHANNEL_ID)
    if not isinstance(channel, discord.TextChannel):
        logging.warning('FreakyComedy: Willkommenskanal fehlt')
        return
    embed = discord.Embed(title='🎉 Willkommen bei FreakyComedy!',
        description=f'Hallo {member.mention}! 👋\n\nWillkommen bei **FreakyComedy**! 💜 Schön, dass Du da bist.\n\n🔐 Hol Dir Deine Rolle **Freaky Fan** in <#{FREAKY_VERIFY_CHANNEL_ID}> über den grünen Verifizierungsbutton.\n\n😂 Fühl Dich wohl und hab ganz viel Spaß! Bei Fragen wende Dich gerne an **Freaky** oder das **Team Freaky**.',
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

# LIVE-Abfrage: unbekannt ist nicht offline; bei Fehlern langsam erneut prüfen.
_tt_live_failures = 0
_tt_live_next = 0.0

async def tt_live_fallback():
    proc = await asyncio.create_subprocess_exec(
        sys.executable, '-m', 'yt_dlp', '--ignore-config', '--skip-download',
        '--no-playlist', '--socket-timeout', '12', '--retries', '0',
        '--extractor-retries', '0', '--dump-single-json', TT_PROFILE+'/live',
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=35)
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.communicate()
    if proc.returncode == 0:
        data = json.loads(out)
        if data.get('is_live') is True or data.get('live_status') == 'is_live':
            return True
    # yt-dlp kann bei TikTok-Fehlern fälschlich offline melden.
    return None

@tasks.loop(seconds=60)
async def tt_live_loop():
    global _tt_live_failures, _tt_live_next
    if bot.get_guild(FREAKY_GUILD_ID) is None or time.monotonic() < _tt_live_next:
        return
    try:
        live = None
        try:
            from TikTokLive import TikTokLiveClient
            client = TikTokLiveClient(unique_id='@'+TT_USER)
            result = await asyncio.wait_for(client.is_live(), timeout=40)
            if isinstance(result, bool):
                live = result
        except Exception as exc:
            logging.warning('TikTok LIVE: Hauptabfrage fehlgeschlagen (%s); pruefe Alternative', type(exc).__name__)
        if live is None:
            try:
                live = await tt_live_fallback()
            except Exception as exc:
                logging.warning('TikTok LIVE: Alternative fehlgeschlagen (%s)', type(exc).__name__)
        if live is None:
            _tt_live_failures += 1
            delay = min(900, 60 * 2 ** min(_tt_live_failures, 4))
            _tt_live_next = time.monotonic() + delay
            logging.warning('TikTok LIVE: Status unbekannt; erneute Abfrage in %s Sekunden. Gespeicherter Status bleibt erhalten.', delay)
            return
        if _tt_live_failures:
            logging.info('TikTok LIVE: Abfrage wieder erfolgreich')
        _tt_live_failures = 0
        _tt_live_next = 0.0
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
        logging.exception('TikTok LIVE: Verarbeitung fehlgeschlagen')

@bot.listen('on_ready')
async def start_tiktok_notifications():
    if not tt_video_loop.is_running():
        tt_video_loop.start()
    if not tt_live_loop.is_running():
        tt_live_loop.start()

# --- FreakyComedy: Sunshine Live, nur bei Zuhörern ---
MUSIC_CHANNEL_ID = 1581806160032301166
MUSIC_URL = 'https://stream.sunshine-live.de/live/mp3-128/stream.sunshine-live.de/'
music_enabled = True
music_volume = 0.5
music_lock = asyncio.Lock()

async def music_disconnect(guild):
    vc = guild.voice_client
    if vc:
        vc.stop()
        await vc.disconnect(force=True)

async def music_reconcile():
    async with music_lock:
        guild = bot.get_guild(FREAKY_GUILD_ID)
        if guild is None:
            return
        channel = guild.get_channel(MUSIC_CHANNEL_ID)
        if not isinstance(channel, discord.VoiceChannel):
            return
        def wanted():
            return music_enabled and any(not m.bot for m in channel.members)
        if not wanted():
            await music_disconnect(guild)
            return
        vc = guild.voice_client
        if vc and (not vc.is_connected() or vc.channel != channel):
            await music_disconnect(guild)
            vc = None
        if vc is None:
            vc = await channel.connect(timeout=20, reconnect=False, self_deaf=True)
        if vc.is_playing():
            return
        # Never send unencrypted audio while DAVE is negotiated but not ready.
        for _ in range(60):
            if not wanted() or not vc.is_connected():
                await music_disconnect(guild)
                return
            state = vc._connection
            session = getattr(state, 'dave_session', None)
            if getattr(state, 'dave_protocol_version', 0) > 0 and getattr(session, 'ready', False) and getattr(state, 'can_encrypt', False):
                break
            await asyncio.sleep(0.5)
        else:
            logging.warning('Music DAVE TIMEOUT: version=%s ready=%s can_encrypt=%s', getattr(state, 'dave_protocol_version', None), getattr(session, 'ready', None), getattr(state, 'can_encrypt', None))
            await music_disconnect(guild)
            return
        import shutil
        executable = shutil.which('ffmpeg')
        if not executable:
            import imageio_ffmpeg
            executable = imageio_ffmpeg.get_ffmpeg_exe()
        # Decode to PCM; discord.py handles Opus encoding itself.
        logging.info('Music: FFmpeg PCM; executable=%s; DAVE bereit', executable)
        source = discord.FFmpegPCMAudio(MUSIC_URL, executable=executable,
            before_options='-nostdin -rw_timeout 15000000 -reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5',
            options=f'-vn -af volume={music_volume}')
        try:
            vc.play(source, after=lambda error: logging.error('Music player: %s', error) if error else logging.info('Music player beendet'))
        except Exception:
            source.cleanup()
            raise
        logging.info('Music: SUNSHINE LIVE gestartet; DAVE bereit; volume=%s', music_volume)

@tasks.loop(seconds=5)
async def music_loop():
    try:
        await music_reconcile()
    except Exception:
        logging.exception('Music: Fehler beim Verbindungsaufbau oder Abspielen')

@music_loop.before_loop
async def music_before():
    await bot.wait_until_ready()

@bot.listen('on_ready')
async def music_ready():
    if not music_loop.is_running():
        music_loop.start()

class MusicPanel(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
    async def interaction_check(self, i):
        if i.guild_id == FREAKY_GUILD_ID and i.user.guild_permissions.administrator:
            return True
        await i.response.send_message('Nur Administratoren.', ephemeral=True)
        return False
    async def change(self, i, action):
        global music_enabled, music_volume
        await i.response.defer(ephemeral=True)
        if action == 'stop':
            music_enabled = False
        elif action == 'start':
            music_enabled = True
        async with music_lock:
            if action == 'down':
                music_volume = max(0.1, round(music_volume - 0.1, 1))
            elif action == 'up':
                music_volume = min(1.0, round(music_volume + 0.1, 1))
            if action != 'start':
                await music_disconnect(i.guild)
        await i.followup.send(f'Automatik: {"An" if music_enabled else "Aus"} | Lautstärke: {music_volume:.0%}. Musik startet nur mit Zuhörern.', ephemeral=True)
    @discord.ui.button(label='Start', style=discord.ButtonStyle.success, custom_id='freaky_music_start')
    async def start(self, i, b): await self.change(i, 'start')
    @discord.ui.button(label='Stopp', style=discord.ButtonStyle.danger, custom_id='freaky_music_stop')
    async def stop(self, i, b): await self.change(i, 'stop')
    @discord.ui.button(label='Neustart', custom_id='freaky_music_restart')
    async def restart(self, i, b): await self.change(i, 'restart')
    @discord.ui.button(label='Leiser', custom_id='freaky_music_down')
    async def down(self, i, b): await self.change(i, 'down')
    @discord.ui.button(label='Lauter', custom_id='freaky_music_up')
    async def up(self, i, b): await self.change(i, 'up')

@bot.tree.command(name='radiopanel', description='Musiksteuerung veröffentlichen', guild=discord.Object(id=FREAKY_GUILD_ID))
@app_commands.default_permissions(administrator=True)
@app_commands.checks.has_permissions(administrator=True)
async def radiopanel(i: discord.Interaction):
    embed = discord.Embed(title='🎧 FreakyComedy Music Lounge', description=f'☀️ **SUNSHINE LIVE**\nMusik startet automatisch in <#{MUSIC_CHANNEL_ID}>, sobald jemand beitritt.\nSteuerung nur für Administratoren.', color=0x9b30ff)
    await i.response.send_message(embed=embed, view=MusicPanel())

# FreakyComedy – automatische Server-Boost-Danksagung
FREAKY_BOOST_CHANNEL_ID = 1584115677302624349

@bot.listen('on_message')
async def freaky_boost_message(message):
    if message.guild is None or message.guild.id != FREAKY_GUILD_ID:
        return
    if message.type not in (
        discord.MessageType.premium_guild_subscription,
        discord.MessageType.premium_guild_tier_1,
        discord.MessageType.premium_guild_tier_2,
        discord.MessageType.premium_guild_tier_3,
    ):
        return
    channel = message.guild.get_channel(FREAKY_BOOST_CHANNEL_ID)
    if not isinstance(channel, discord.TextChannel):
        logging.warning('FreakyComedy: Boost-Kanal fehlt')
        return
    member = message.author
    embed = discord.Embed(
        title='💎 WOW! EIN NEUER SERVER-BOOST!',
        description=(f'Vielen lieben Dank, {member.mention}, für Deinen Server-Boost! 💜\n\n'
                     'Mit Deiner Unterstützung hilfst Du uns, FreakyComedy noch besser zu machen!\n\n'
                     'Schön, dass Du ein Teil unserer verrückten Community bist! 🥳'),
        color=0x9b30ff, timestamp=discord.utils.utcnow())
    embed.set_thumbnail(url=member.display_avatar.url)
    embed.add_field(name='🚀 Aktuelle Server-Boosts', value=str(message.guild.premium_subscription_count if message.guild.premium_subscription_count is not None else 'Unbekannt'))
    embed.add_field(name='🏆 Aktuelles Boost-Level', value=str(message.guild.premium_tier))
    embed.set_footer(text='💜 Dein Freaky (Chris) & Team Freaky')
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'freaky_boost.png')
    mentions = discord.AllowedMentions(users=[member], roles=False, everyone=False)
    try:
        if os.path.isfile(path):
            embed.set_image(url='attachment://freaky_boost.png')
            await channel.send(content=member.mention, embed=embed, file=discord.File(path, filename='freaky_boost.png'), allowed_mentions=mentions)
        else:
            logging.warning('FreakyComedy: Boost-Bild fehlt')
            await channel.send(content=member.mention, embed=embed, allowed_mentions=mentions)
    except discord.HTTPException:
        logging.exception('FreakyComedy: Boost-Nachricht fehlgeschlagen')

# Abschiedsnachricht – ausschließlich FreakyComedy
FREAKY_LEAVE_CHANNEL_ID = 1585769261086019698

@bot.event
async def on_member_remove(member):
    if member.guild.id != FREAKY_GUILD_ID or member.bot:
        return
    channel = member.guild.get_channel(FREAKY_LEAVE_CHANNEL_ID)
    if not isinstance(channel, discord.TextChannel):
        logging.warning('FreakyComedy: Abschiedskanal nicht gefunden')
        return
    try:
        if not member.guild.chunked:
            await member.guild.chunk(cache=True)
        count = sum(not m.bot and m.id != member.id for m in member.guild.members)
        name = discord.utils.escape_markdown(member.display_name)
        embed = discord.Embed(
            title='💜 Ein Freaky weniger!',
            description=(f'**{name}** hat die FreakyComedy-Familie verlassen.\n\n'
                         'Schade, dass Du gehst! Wir wünschen Dir alles Gute auf Deinem weiteren Weg.\n\n'
                         'Unsere Tür bleibt für Dich offen – einmal Freaky, immer Freaky! 😈'),
            color=0x9333ea, timestamp=discord.utils.utcnow())
        embed.add_field(name='👥 Verbleibende Mitglieder', value=str(count), inline=False)
        embed.set_footer(text='Dein Team FreakyComedy 💜')
        embed.set_thumbnail(url=member.display_avatar.url)
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'freaky_abschied.png')
        if os.path.isfile(path):
            embed.set_image(url='attachment://freaky_abschied.png')
            await channel.send(embed=embed, file=discord.File(path, filename='freaky_abschied.png'), allowed_mentions=discord.AllowedMentions.none())
        else:
            logging.warning('FreakyComedy: Abschiedsbild fehlt')
            await channel.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
    except (OSError, discord.HTTPException):
        logging.exception('FreakyComedy: Abschiedsnachricht fehlgeschlagen')

bot.run(os.environ['DISCORD_TOKEN'])
