"""Render the web interface from discovered components."""

import html
import json
import re

from portable import FIXED, STANDARD, language, languages, snapshot


def render(asset, hashes):
    if asset.name not in ('index.html','app.js','app.css'):
        return asset.read_bytes()
    app = asset.parents[2]
    mods, items, parts, errors = snapshot(app, hashes)
    source = asset.read_text(encoding='utf8')
    pages = [k for k in STANDARD if k in mods] + [k for k in mods if k not in STANDARD + FIXED]
    if asset.name == 'index.html':
        extra = ''.join('<button type="button" data-language="'+lang+'">'+lang.upper()+'</button>' for lang in languages(app) if lang not in ('ru','en'))
        source = source.replace('data-language="en">EN</button>','data-language="en">EN</button>'+extra)
        links = dict(re.findall(r'(<div class="nav-module" data-module="([a-z]+)".*?</div>)',source))
        templates = {k:v for v,k in links.items()}
        nav = []
        sections = []
        for key in pages:
            link = templates.get(key, templates['development'].replace('development',key))
            nav.append(re.sub(r'(<span class="nav-label"[^>]*>).*?</span>',lambda m:m[1]+html.escape(mods[key]['en'])+'</span>',link))
            sections.append('<section class="page" data-view="{0}"><div class="card-grid"><!--module:{0}--></div></section>'.format(key))
        a = source.index('<div class="nav-module"')
        b = source.index('<div class="nav-module nav-settings">') if '<div class="nav-module nav-settings">' in source else source.index('<a class="nav-item" href="#settings"')
        source = source[:a] + '\n'.join(nav) + source[b:]
        a = source.index('<section class="page" data-view="system"')
        b = source.index('<section class="page" data-view="settings"')
        source = source[:a] + '\n'.join(sections) + source[b:]
        for key in pages + ['home','settings']:
            cards = []
            for code,item in items.items():
                if item['module'] == key:
                    cards.append(parts[code].get('card.html') or ('<article class="card" data-order-id="'+code+'"><div class="card-header"><h2></h2></div><div class="card-body"></div></article>'))
            source = source.replace('<!--module:'+key+'-->', '\n'.join(cards))
    elif asset.name == 'app.css':
        source += '\n'+'\n'.join(files[name] for files in parts.values() for name in files if name.startswith('css/') and name.endswith('.css'))
    else:
        pinned = {'x4-manager-module-order': [key for key in pages if mods[key]['pinned']]}
        for key in pages + ['home','settings']:
            pinned['x4-manager-card-order-'+key] = [
                code for code,item in items.items() if item['module']==key and item['pinned']
            ]
        source = source.replace('/*pinned-order*/{}',json.dumps(pinned))
        views = json.dumps(['home']+pages)
        source = source.replace('["home", "development", "system", "equipment"]',views).replace('["home", "system", "equipment", "development", "settings"]',json.dumps(['home']+pages+['settings'])).replace('["home", "system", "equipment", "development"]',views)
        source = re.sub(r'var moduleVersions = \{[^}]*\}',lambda _: 'var moduleVersions = '+json.dumps({k:m['version'] for k,m in mods.items()}),source)
        def extension_script(match):
            files=parts.get(match[1],{})
            script=files.get('client.js','')
            return re.sub(r'/\*tab:([a-z_]+)\*/',lambda tab:files.get(tab[1]+'/client.js',''),script)
        source = re.sub(r'/\*extension:([a-z0-9-]+)\*/',extension_script,source)
        standalone = [files['init.js'].replace('/*component-locales*/',json.dumps(items[code]['locales']))
                      for code,files in parts.items() if 'init.js' in files]
        source = source.replace('/*standalone-extensions*/','\n'.join(standalone))
        source = source.replace('/*extension-locales*/',json.dumps({k:v['locales'] for k,v in items.items()}))
        favorites={lang:mods['settings']['locales'][lang] for lang in languages(app)} if 'settings' in mods else {}
        source=source.replace('/*favorite-labels*/null',json.dumps(favorites)).replace('/*dependency-labels*/null',json.dumps(favorites))
        messages = {}
        for lang in languages(app):
            labels = language(app / 'core',lang)
            labels.update({key:m['locales'][lang]['title'] for key,m in mods.items()})
            if 'orderHelp' in favorites.get(lang,{}):
                labels['orderHelp']=favorites[lang]['orderHelp']
            messages[lang] = labels
        source = source.replace('/*core-labels*/',json.dumps(messages))
        history = {k:dict(version=v['version'],history=v['history'])
                   for group in (mods,items) for k,v in group.items()}
        if 'settings' in history:
            history['settings-layout']=history['settings']
        keys=('versionHistory','currentVersion','closeVersionDialog','migrationDate','noVersionDate')
        labels={lang:{key:values.get(key) or messages['en'].get(key,key) for key in keys}
                for lang,values in messages.items()}
        source = source.replace('/*history-labels*/',json.dumps(labels))
        source = source.replace('/*component-history*/',json.dumps(history))
    return source.encode()
