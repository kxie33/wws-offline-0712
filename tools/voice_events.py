"""Read legacy voice bank paths and match events shared by multiple crews."""


def voice_paths(root):
    for event in root.iter('ExternalEvent'):
        for node in event.findall('Container'):
            for path in node.findall('Path'):
                states = {s.findtext('Name'): s.findtext('Value') for s in path.findall('StateList/State')}
                crew = states.pop('CrewName', None)
                files = [s.text for s in path.findall('FilesList/File/Name')]
                yield (event.findtext('Name'), tuple(sorted(states.items()))), crew, files, node, path


def match_voice(key, files, references, *, by_plane_type=False):
    """Map legacy events by shared clips, keeping radio directions separate."""
    event, states = key
    if event in ('Play_quick_commands', 'Play_quick_commands_receive'):
        return ('Play_VO_Quick_Commands' + ('_Receive' if event.endswith('_receive') else ''),
                (('VO_Quick_Commands', states[0][1]),))
    if event == 'Play_Start_Battle':
        return 'Play_VO_Start_Battle', ()
    if event == 'Play_Pilots_ID' or files == ['TISHINA.wem']:
        return None
    matches = set().union(*(references[f.lower()] for f in files))
    if event == 'Play_Pilots_Status':
        matches = {k for k in matches if k[0] == 'Play_VO_Pilots_Status'}
        if by_plane_type:
            matches = {k for k in matches if dict(k[1]).get('Plane_Type') == dict(states)['Plane_Type']}
    if event == 'Play_Help':
        matches = {k for k in matches if k[1] == states}
    if len(matches) != 1:
        raise ValueError((key, matches))
    return matches.pop()
