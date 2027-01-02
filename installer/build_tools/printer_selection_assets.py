"""Bundle mandatory printer selection UI into the core assets."""
import json


def javascript(root):
    folder=root/'core/printer_selection'
    labels={lang:json.loads((folder/'languages'/ (lang+'.json')).read_text()) for lang in ('ru','en')}
    return ('/* printer-selection:start */\nconst X4PrinterSelectionLabels = '+
            json.dumps(labels,ensure_ascii=False)+';\n'+(folder/'modal.js').read_text()+
            '\n'+(folder/'macros_visibility.js').read_text()+'\n'+(folder/'client.js').read_text()+'\n/* printer-selection:end */')


def css(root):
    return '/* printer-selection:start */\n'+(root/'core/printer_selection/css/modal.css').read_text()+'\n'+(root/'core/printer_selection/css/warning.css').read_text()+'\n/* printer-selection:end */'
