"""Reference hard-assertion evaluator. No runtime, model judge, or reply matching."""
MISSING = object()

def pointer(document, path):
    value = document
    for token in path.split('/')[1:]:
        token = token.replace('~1', '/').replace('~0', '~')
        if isinstance(value, dict):
            value = value.get(token, MISSING)
        elif isinstance(value, list) and token.isdecimal() and int(token) < len(value):
            value = value[int(token)]
        else:
            return MISSING
        if value is MISSING:
            return MISSING
    return value

def evaluate(snapshot, assertion):
    value = pointer(snapshot, assertion['path'])
    op = assertion['operator']
    if op == 'absent':
        passed = value is MISSING or value is None
    elif op == 'present':
        passed = value is not MISSING and value is not None
    elif value is MISSING:
        passed = False
    elif op == 'equals':
        passed = type(value) is type(assertion['expected']) and value == assertion['expected']
    elif op in ('greater_than', 'greater_or_equal'):
        expected = assertion['expected']
        numeric = type(value) in (int, float) and type(expected) in (int, float)
        passed = numeric and (value > expected if op == 'greater_than' else value >= expected)
    else:
        raise ValueError('Unsupported assertion operator: ' + op)
    return {**assertion, 'actual': '<MISSING>' if value is MISSING else value,
            'passed': bool(passed)}

def combine(machine_results, reviews, execution_status='completed'):
    """Fail closed on hard errors. Unreviewed flexible behavior stays unknown."""
    if execution_status != 'completed':
        return execution_status
    if any(not item['passed'] for item in machine_results):
        return 'failed'
    if any(item.get('score') == 0 or item.get('verdict') == 'fail' for item in reviews):
        return 'failed'
    if not reviews or any(item.get('verdict') not in ('pass', 'fail') or item.get('score') not in (0, 1, 2) for item in reviews):
        return 'pending_review'
    if any(item.get('score') == 1 for item in reviews):
        return 'needs_improvement'
    return 'passed'
