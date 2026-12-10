"""Starting layouts available from the project menu."""
from studio_model import validate_project


def templates():
    dark = "#211e30"
    ink = "#f8f5ff"

    def widget(id, kind, label, rect, color, *, icon="", size=20, text=ink, **extra):
        x, y, w, h = rect
        return dict(id=id, type=kind, label=label, x=x, y=y, w=w, h=h,
                    color=color, textColor=text, size=size, icon=icon, **extra)

    def button(id, name, rect, color, kind, target, icon, **kwargs):
        return widget(id, "button", name, rect, color, icon=icon,
                      action={"type": kind, "target": target}, **kwargs)

    tools = [("calculator", "Calculator", "calculator"), ("keypad", "Keypad", "keyboard"),
             ("music", "Music", "headphones"), ("stats", "System stats", "activity"),
             ("memo", "Memo", "note"), ("touchpad", "Touchpad", "monitor"),
             ("settings", "Settings", "settings"), ("display", "Display", "sun"),
             ("lighting", "Lighting", "bolt"), ("gif", "GIF player", "play")]
    grid = [button(id, name, (12 + i % 2 * 151, 57 + i // 2 * 71, 145, 65),
                   "#39334b", "native", id, icon, size=16) for i, (id, name, icon) in enumerate(tools)]
    title = widget("title", "label", "Keyboard tools", (12, 10, 296, 40), dark, size=28)
    tool_page = {"id":"tools", "name":"Keyboard tools", "background":dark, "widgets":[title, *grid,
                button("back","Home",(12,421,296,46),"#574978","page","home","home",size=17)]}
    home = {"id":"home","name":"Home","background":dark,"widgets":[
        widget("heading","label","Command deck",(12,9,296,44),dark,size=31),
        button("discord","Discord",(12,67,296,105),"#7757c4","discord","","chat",size=30),
        button("game","Portal 2",(12,183,144,96),"#a4ccae","steam","620","gamepad",text="#1f3328",size=20),
        button("calc","Calculator",(164,183,144,96),"#ecbba2","native","calculator","calculator",text="#3d2a27",size=18),
        widget("clock","value","Local time",(12,290,296,80),"#383347",size=17,source={"type":"clock","target":"HH:mm"}),
        button("tools","Keyboard tools",(12,381,296,84),"#534272","page","tools","grid",size=23),
    ]}
    game = {"id":"home","name":"Game desk","background":"#18272b","widgets":[
        widget("title","label","Game desk",(12,8,296,48),"#18272b",size=31),
        widget("wins","value","Session wins",(12,68,145,96),"#30434b",
               source={"type":"counter","target":"Wins"}),
        button("add-win","Add a win",(164,68,144,96),"#9bc9ae","counter","Wins","gamepad",text="#132b23"),
        widget("score","value","Player score",(12,178,296,86),"#30434b",
               source={"type":"json","target":"Game data","key":"player.score"}),
        button("music","Play / Pause",(12,278,145,75),"#554a71","media","playpause","play",size=17),
        button("next","Next track",(164,278,144,75),"#554a71","media","next","music",size=17),
        button("discord","Discord",(12,367,296,92),"#7060a6","discord","","chat"),
    ]}
    def codex_field(id, key, label, rect, fill, **options):
        return widget(id, "value", label, rect, fill, size=12, text="#e7edf1",
                      source={"type": "json", "target": "Codex status", "key": key}, **options)

    codex = {"id": "threads", "name": "Threads", "background": "#17252b", "widgets": [
        widget("title", "label", "Codex Companion", (12, 6, 296, 45), "#17252b", size=28),
        codex_field("summary", "summary", "Thread activity", (12, 55, 296, 53), "#245045"),
    ]}
    for slot in range(3):
        y = 116 + slot * 95
        tap = {"type": "event", "target": f"codex.threads.open.{slot}"}
        codex["widgets"].extend([
            codex_field(f"name-{slot}", f"threads.{slot}.name", "Thread", (12, y, 296, 44), "#2a3d47", action=tap),
            codex_field(f"state-{slot}", f"threads.{slot}.status", "Status", (12, y+44, 296, 44), "#23343b", action=tap),
        ])
    codex["widgets"].extend([
        button("prev", "Previous", (12, 410, 144, 58), "#35474f", "event", "codex.threads.previous", "", size=18),
        button("next", "Next", (164, 410, 144, 58), "#416c65", "event", "codex.threads.next", "", size=18),
    ])
    return {k:validate_project(p) for k,p in {
        "starter":{"version":1,"name":"Desk setup","pages":[home,tool_page]},
        "game":{"version":1,"name":"Game desk","pages":[game]},
        "codex":{"version":1,"name":"Codex Companion","pages":[codex]},
        "stock":{"version":1,"name":"Factory tools","pages":[{"id":"home","name":"Home",
                 "background":dark,"widgets":[title,*grid]}]},
        "blank":{"version":1,"name":"Untitled project","pages":[{"id":"home","name":"Home",
                 "background":dark,"widgets":[]}]}
    }.items()}
