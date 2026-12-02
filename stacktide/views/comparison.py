def signatures(step):
    return tuple((entry['pool'], entry['start'], entry['end'], entry['outcome']) for entry in step['attempts'])


def compare_results(left, right):
    previous = left['steps']
    current = right['steps']
    rows = []
    for key in sorted(previous.keys() | current.keys()):
        old, new = previous.get(key), current.get(key)
        if old is None or new is None:
            kind = 'added' if old is None else 'removed'
        elif (old['status'], old['causes'], signatures(old)) == (new['status'], new['causes'], signatures(new)):
            kind = 'unchanged'
        else:
            kind = 'changed'
        rows.append({'step': key, 'kind': kind,
                     'before': old['status'] if old else None, 'after': new['status'] if new else None,
                     'before_finish': old['attempts'][-1]['end'] if old and old['attempts'] else None,
                     'after_finish': new['attempts'][-1]['end'] if new and new['attempts'] else None})
    return {'left': left['summary'], 'right': right['summary'],
            'finish_delta': right['summary']['finish'] - left['summary']['finish'], 'steps': rows}
