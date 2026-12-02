from ..model.errors import InputError


def edge_lookup(step):
    table = {}
    for group in step.groups:
        for edge in group.sources:
            table[(group.id, edge.source)] = edge
    return table


def validate_pins(scenario, pins):
    """A pin fixes which distinct sources satisfy each group for a replayable plan."""
    if not isinstance(pins, dict):
        raise InputError('selections', '择源方案需要按任务编号的对象')
    steps = {step.id: step for step in scenario.steps}
    unknown = set(pins) - set(steps)
    if unknown:
        raise InputError('selections', f'任务 {min(unknown)} 不在场景中')
    normalized = {}
    for key, groups in pins.items():
        step = steps[key]
        if not isinstance(groups, dict):
            raise InputError(f'selections.{key}', '每个任务的择源需要按分组编号的对象')
        known = {group.id: group for group in step.groups}
        bad_groups = set(groups) - set(known)
        if bad_groups:
            raise InputError(f'selections.{key}', f'分组 {min(bad_groups)} 不在任务 {key} 上')
        row = {}
        for group_id, raw_sources in groups.items():
            group = known[group_id]
            if not isinstance(raw_sources, list) or not raw_sources:
                raise InputError(f'selections.{key}.{group_id}', '需要非空的来源数组')
            sources = tuple(sorted(raw_sources))
            if len(sources) != len(set(sources)) or len(sources) != group.need:
                raise InputError(f'selections.{key}.{group_id}', f'需要恰好 {group.need} 个不同来源')
            allowed = {edge.source for edge in group.sources}
            illegal = [source for source in sources if source not in allowed]
            if illegal:
                raise InputError(f'selections.{key}.{group_id}', f'来源 {illegal[0]} 不属于该分组')
            row[group_id] = sources
        normalized[key] = row
    return normalized


def resolve_selections(step, publications, pins):
    """Pinned sources win; otherwise take the earliest successful sources deterministically."""
    chosen = {}
    pinned = pins.get(step.id, {}) if pins else {}
    for group in step.groups:
        if group.id in pinned:
            chosen[group.id] = pinned[group.id]
            continue
        viable = [edge.source for edge in group.sources if edge.source in publications]
        viable.sort(key=lambda source: (publications[source].end, source))
        chosen[group.id] = tuple(viable[:group.need])
    return chosen


def readiness(step, publications, terminal, pins=None):
    """Return (state, detail). state is ready, waiting, blocked or short."""
    required = [edge.source for edge in step.inputs]
    blocked = [source for source in required if source in terminal and source not in publications]
    if blocked:
        return 'blocked', blocked
    if any(source not in publications for source in required):
        return 'waiting', None
    pinned = (pins or {}).get(step.id, {})
    shortage = []
    for group in step.groups:
        if group.id in pinned:
            # A fixed plan waits for exactly its pinned sources; a dead pin invalidates the plan.
            wanted = pinned[group.id]
            if any(source in terminal and source not in publications for source in wanted):
                return 'blocked', list(wanted)
            if any(source not in publications for source in wanted):
                return 'waiting', None
            continue
        viable = [edge.source for edge in group.sources if edge.source in publications]
        pending = [edge.source for edge in group.sources
                   if edge.source not in publications and edge.source not in terminal]
        if len(viable) >= group.need:
            continue
        if len(viable) + len(pending) >= group.need:
            return 'waiting', None
        dead = sorted(edge.source for edge in group.sources
                      if edge.source in terminal and edge.source not in publications)
        shortage.append({'group': group.id, 'need': group.need, 'viable': len(viable),
                         'dead': dead, 'sources': len(group.sources)})
    if shortage:
        return 'short', shortage
    return 'ready', None


def chosen_edges(step, chosen):
    """All effective input edges with their group label (None for required inputs)."""
    for edge in step.inputs:
        yield edge, None
    for group in step.groups:
        table = {edge.source: edge for edge in group.sources}
        for source in chosen[group.id]:
            yield table[source], group.id
