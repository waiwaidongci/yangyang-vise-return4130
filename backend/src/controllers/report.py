from fastapi.responses import Response

from src.services.reviews import review_info
from src.services.runs import current_result, export_table, get_run, run_info, withdrawn_families
from src.utils.csv_files import write_rows


def report_detail(session, run_id, actor):
    run, review = get_run(session, run_id, actor)
    withdrawn = withdrawn_families(session, run)
    result = current_result(run.result, withdrawn) if run.result else None
    return {**run_info(run, review), 'epoch': run.epoch, 'withdrawn_families': sorted(withdrawn),
            'result': result, 'error': run.error, 'review': review_info(review) if review else None}


def report_csv(session, run_id, key, actor):
    table = export_table(session, run_id, key, actor)
    return Response(write_rows(table['columns'], table['rows']), media_type='text/csv',
                    headers={'Content-Disposition': f'attachment; filename="run-{run_id}-{table["key"]}.csv"'})
