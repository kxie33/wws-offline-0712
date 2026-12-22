"""Install the native 1219756 asymmetric button into an offline staging tree."""
from pathlib import Path
import sys
import xml.etree.ElementTree as ET
from packages import package_files

UI = 'gui/unbound/modal_battle_type_chooser.xml'
SFM = 'gui/sfm/lobby.txt'
URLS = 'gui_urls.xml'


def offline_operation(dialog):
    """Use the common card click pattern without the unavailable weekly operation data."""
    start = dialog.index('<block className="ModalBattleTypeRendererPVE">')
    end = dialog.index('<block className="ModalBattleTypeRendererCommon">', start)
    card = """<block className="ModalBattleTypeRendererPVE">
        <bind name="firstEntityDH" value="'dockDataEntity'; CC.dockDataMarker"/>
        <bind name="watchDH" value="'battleTypeChooserVisible'; ['dockDataEntity.dockData.evBattleChooserChanged']; dockDataEntity.dockData.battleChooserVisible"/>
        <bind name="fade" value="battleTypeChooserVisible; 0; {alpha: 0}; {alpha: 1, top: 0}; {alpha: 0}"/>
        <bind name="name" value="'offlineOperationsCard'"/>
        <style>
            <width value="220px"/>
            <marginLeft value="1280:8,1920:32aw"/>
            <marginRight value="1280:8,1920:32aw"/>
            <marginBottom value="4px"/>
            <backgroundColor value="0x01000000"/>
        </style>
        <block>
            <styleClass value="$MiddleAligned"/>
            <bind name="style" value="'width'; _isSmallView ? '80px' : '136px'"/>
            <bind name="style" value="'height'; _isSmallView ? '80px' : '136px'"/>
            <bind name="controller" value="lesta.unbound.controls.UbInteractiveController"/>
            <bind name="clickSplit"/>
            <bind name="request" value="'left_click'; 'asymmetric0712'; {}"/>
            <bind name="soundOn" value="'left_click'; 'press'; 'default_button'"/>
            <block>
                <styleClass value="$Fullsize"/>
                <style><hitTest value="false"/></style>
                <bind name="child" value="_isSmallView ? 0 : 1; {_status: 0, _type: _type, _selected: false, _pveIconLabel: 'PVEBattle'}; 'BattleTypeIconSmall'; 'BattleTypeIconBig'"/>
            </block>
        </block>
        <block>
            <bind name="instance" value="'ResizableButtonDock'; {_label: '行动简报', _request: 'operations0712', _enabled: true, _name: 'otherOperation'}"/>
        </block>
    </block>
    """
    return dialog[:start] + card + dialog[end:]


def operation_browser(lobby, urls):
    anchor = 'on [request.asymmetric0712 key.F8.down] Asymmetric0712 [WebBrowser]'
    assert lobby.count(anchor) == 1 and 'request.operations0712' not in lobby
    lobby = lobby.replace('request.asymmetric0712 request.webBrowser]',
                          'request.asymmetric0712 request.operations0712 request.webBrowser]')
    lobby = lobby.replace(anchor, """on request.operations0712 Operations0712 [WebBrowser]
        {
            data '{ "browserTextureName" : "BrowserRender", "url": "operations0712", "fullInput": true }'
            on cnxt.enterBalancer send cnxt.closeBrowser
        }

        """ + anchor)
    pos = lobby.index('{', lobby.index(anchor)) + 1
    lobby = lobby[:pos] + '\n            on cnxt.enterBalancer send cnxt.closeBrowser' + lobby[pos:]
    assert '<asymmetric0712>' in urls and '<operations0712>' not in urls
    urls = urls.replace('<asymmetric0712>', '<operations0712>http://127.0.0.1:20714/operations-card</operations0712>\n        <asymmetric0712>')
    return lobby, urls


def build(client, dest):
    mods = client/'bin/1219756/res_mods/0.7.12.0'
    def read(name):
        file = mods/name
        if file.exists():
            return file.read_bytes().decode('utf8')
        if name != UI:
            raise ValueError('Install the offline client first')
        _,path,data = package_files(client,'1219756','gui',[file.name])[file.name]
        assert path == UI
        return data.decode('utf8')

    dialog, lobby, urls = map(read,(UI,SFM,URLS))
    if any('asymmetric0712' in text for text in (dialog,lobby,urls)):
        raise ValueError('Already patched')
    # Place the control above the other layers, outside the header stack.
    end_modal = dialog.rindex('</block>')
    dialog = dialog[:end_modal]+"""
        <block>
            <styleClass value="$MiddleAlignedAbsolutely"/>
            <styleClass value="$MiddleVAligned"/>
            <style>
                <width value="220px"/>
                <height value="182px"/>
                <backgroundColor value="0x01000000"/>
            </style>
            <bind name="name" value="'asymmetric0712'"/>
            <bind name="action" value="'click'; 'setBattleType'; {battleType: BattleTypes.RANDOM_BATTLE}"/>
            <bind name="request" value="'click'; 'asymmetric0712'; {}"/>
            <block>
                <bind name="controller" value="lesta.unbound.controls.UbInteractiveController; null; 'battleType_'"/>
                <styleClass value="$FullsizeAbsolute"/>
                <style><backgroundColor value="0x01000000"/></style>
                <bind name="tooltip" value="'SimpleTooltip'; {tooltipText: '6 vs 12   III–XI   110%'}; 0"/>
            </block>
            <block>
                <style><width value="100%"/><hitTest value="false"/></style>
                <bind name="transition" value="rollOver &amp;&amp; !(battleType_mouseDown); 0.06; {alpha: 0.85}; {alpha: 1}; {alpha: 0.85}"/>
                <block>
                    <styleClass value="$MiddleAligned"/>
                    <style>
                        <width value="136px"/>
                        <height value="136px"/>
                        <marginBottom value="16px"/>
                    </style>
                    <bind name="instance" value="'BattleTypeIconBig'; {_type: BattleTypes.COOPERATIVE_BATTLE, _status: 0, _selected: rollOver}"/>
                </block>
                <block type="text">
                    <style>
                        <width value="100%"/>
                        <textAlign value="center"/>
                        <leading value="-2"/>
                    </style>
                    <styleClass value="$TextDefaultBold21NM"/>
                    <bind name="class" value="rollOver ? '$FontColorWhite' : '$FontColorBlueish'"/>
                    <bind name="text" value="'不对称作战'"/>
                </block>
            </block>
        </block>
    """+dialog[end_modal:]
    begin = lobby.index('on request.modalSelectBattleType Visible')
    end = lobby.index('on request.showClanBattlesSchedule',begin)
    section = lobby[begin:end]
    assert section.count('request.modalSelectPVEOperation]')==2
    lobby = lobby[:begin]+section.replace('request.modalSelectPVEOperation]',
        'request.modalSelectPVEOperation request.asymmetric0712 request.webBrowser]')+lobby[end:]
    anchor = 'on [key.F9.down up.openLocalSettings0712] LocalSettings0712 [WebBrowser]'
    assert lobby.count(anchor)==1
    lobby = lobby.replace(anchor,"""on [request.asymmetric0712 key.F8.down] Asymmetric0712 [WebBrowser]
        {
            data '{ "browserTextureName" : "BrowserRender", "url": "asymmetric0712", "fullInput": true }'
        }

        """+anchor)
    anchor='<localSettings0712>'
    assert anchor in urls
    urls = urls.replace(anchor,'<asymmetric0712>http://127.0.0.1:20714/asymmetric</asymmetric0712>\n        '+anchor)
    dialog=offline_operation(dialog)
    lobby,urls=operation_browser(lobby,urls)
    for name,text in [(UI,dialog),(URLS,urls),(SFM,lobby)]:
        if name.endswith('.xml'):
            ET.fromstring(text.encode('utf8'))
        path = dest/name
        path.parent.mkdir(exist_ok=True,parents=True)
        path.write_bytes(text.encode('utf8'))


if __name__=='__main__':
    build(Path(sys.argv[1]),Path(sys.argv[2]))
