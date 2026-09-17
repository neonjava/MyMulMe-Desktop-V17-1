def deduplicate_results(results):
    # we need db
    from mymulme.db import get_db
    db = get_db()
    seen_groups = set()
    final_results = []
    suppressed = 0
    
    for r in results:
        pid = r["photo_id"] if isinstance(r, dict) and "photo_id" in r else r["id"] if isinstance(r, dict) else r[0]
        row = db.photo(pid)
        if not row: continue
        
        group_id = row.get("duplicate_group_id")
        if not group_id:
            group_id = f"group_{pid}"
            
        if group_id in seen_groups:
            suppressed += 1
            continue
            
        seen_groups.add(group_id)
        if isinstance(r, dict):
            r["duplicate_group_id"] = group_id
        final_results.append(r)
        
    return final_results, suppressed
