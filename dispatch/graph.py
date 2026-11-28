from collections import Counter, defaultdict, deque


def has_directed_cycle(edges):
    outgoing = defaultdict(set)
    indegree = Counter()
    for reviewer, author in set(edges):
        outgoing[reviewer].add(author)
        indegree.setdefault(reviewer, 0)
        indegree[author] += 1
    ready = deque(vertex for vertex in indegree if not indegree[vertex])
    removed = 0
    while ready:
        vertex = ready.popleft()
        removed += 1
        for target in outgoing[vertex]:
            indegree[target] -= 1
            if not indegree[target]:
                ready.append(target)
    return removed != len(indegree)
