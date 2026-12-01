"""Validate specification structure/fixture grounding, not product performance."""
import argparse, hashlib, json
from pathlib import Path
from jsonschema import Draft202012Validator
from oracle import evaluate, combine

P = Path(__file__).resolve().parent

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--repo', type=Path, help='Optional current checkout for fixture-drift preflight')
    args = parser.parse_args()
    suite = json.loads((P/'scenarios.json').read_text())
    schema = json.loads((P/'scenarios.schema.json').read_text())
    Draft202012Validator.check_schema(schema)
    Draft202012Validator(schema).validate(suite)
    ids = [c['case_id'] for c in suite['cases']]
    assert len(ids) == len(set(ids)) == 10
    assert sum(c['priority'] == 'P0' for c in suite['cases']) == 8
    assert sum(c['priority'] == 'P1' for c in suite['cases']) == 2
    fixture_path = args.repo/'data/listings.json' if args.repo else P/'fixtures.listings.json'
    actual_hash = hashlib.sha256(fixture_path.read_bytes()).hexdigest()
    assert actual_hash == suite['fixture_sha256'], 'Fixture drift: review/reversion spec before running'
    inventory = {x['listing_id']:x for x in json.loads(fixture_path.read_text())}
    assert inventory['LEAD19']['available'] and inventory['LEAD19']['price_vnd'] <= 26000000
    assert inventory['LEAD19']['paperwork'] == 'ready'
    assert inventory['AB21']['price_vnd'] == 32000000
    assert inventory['VISION20']['paperwork'] == 'pending_original_record'
    assert inventory['JANUS22']['available']
    assert not any(x['available'] and x['brand']=='Honda' and x['location']=='HCM' and x['price_vnd'] <= 10000000 for x in inventory.values())
    assertion_count = 0
    for c in suite['cases']:
        step_ids = [s['step_id'] for s in c['steps']]
        assert len(step_ids) == len(set(step_ids)), c['case_id']
        for temporal in c.get('temporal_assertions', []):
            assert temporal['after'] in step_ids and temporal['compare_to'] in step_ids
            assert step_ids.index(temporal['after']) > step_ids.index(temporal['compare_to'])
        for s in c['steps']:
            assertion_count += len(s['assertions'])
        assertion_count += len(c['terminal_assertions'])
    # Meaningful oracle edge cases: missing counts cannot pass as zero,
    # false is not numeric zero, and unreviewed behavior is never green.
    missing = evaluate({}, {'path':'/db/bookings/count','operator':'equals','expected':0})
    assert not missing['passed']
    assert not evaluate({'x':False}, {'path':'/x','operator':'equals','expected':0})['passed']
    assert evaluate({'x':None}, {'path':'/x','operator':'absent'})['passed']
    assert evaluate({'x':2}, {'path':'/x','operator':'greater_or_equal','expected':2})['passed']
    assert combine([{'passed':True}], [{'verdict':'pending_review'}]) == 'pending_review'
    assert combine([{'passed':False}], [{'verdict':'pass','score':2}]) == 'failed'
    print(json.dumps({'specification_valid':True,'cases':10,'P0':8,'P1':2,'machine_assertions':assertion_count,
        'fixture_hash_matches':True,'oracle_edge_checks_passed':True,
        'product_tests_executed':False}, indent=2))

if __name__ == '__main__': main()
