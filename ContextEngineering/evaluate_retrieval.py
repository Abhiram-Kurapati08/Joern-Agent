"""Run from project root with python -B ContextEngineering/evaluate_retrieval.py."""
import search
from retrieval import prepare, select_seeds
from catalog import runs, read, save, Path

# Labels chosen from source before running this benchmark. One intended method per question.
CASES = {
    'AdminServices.java': [
        ('Where is admin password checked?', 'validateAdminCredentials'),
        ('Which method changes the saved administrator password when it is not blank?', 'update'),
        ('List all administrators', 'getAll'),
        ('Look up a single administrator by ID', 'getAdmin'),
        ('Remove an administrator by ID', 'delete'),
        ('Create an administrator account', 'addAdmin')],
    'Member.java': [
        ('What rules prevent borrowing a fourth book?', 'borrowBook'),
        ('How does a member give a book back?', 'returnBook'),
        ('Display the member details', 'printMemberInfo')],
    'ClinicServiceTests.java': [
        ('Which test retrieves the visits of a pet by ID?', 'shouldFindVisitsByPetId'),
        ('Where are veterinarian specialties checked?', 'shouldFindVets'),
        ('Which test registers a new owner?', 'shouldInsertOwner'),
        ('Which test rejects duplicate pet names for one owner?', 'shouldFailToInsertDuplicatePetNameForSameOwner')],
    'Calculator.java': [
        ('Turn off the calculator buttons', 'disable'),
        ('Where are the arithmetic operations performed?', 'arithemetic_operator'),
        ('Make the calculator buttons usable again', 'enable')],
}
if __name__=='__main__':
    results=[]
    for name,cases in CASES.items():
        folder,= [p for p in runs() if Path(read(p/'manifest.json')['source_file']).name==name]
        catalog=read(folder/'catalog/function_catalog.json')
        for query,expected in cases:
            fid,=[r['function_id'] for r in catalog['functions'] if r['name']==expected]
            plan=prepare([folder],query,3)
            out=select_seeds(plan,[folder],search)
            rank=next((s['rank'] for s in out['seeds'] if s['function_id']==fid),None)
            results.append(dict(expected=expected,expected_id=fid,rank=rank,**out))
            print(expected,rank,[(s['name'],round(s['cosine'],5)) for s in out['seeds']],flush=True)
    for k in (1,3):
        hits=sum(x['rank'] is not None and x['rank']<=k for x in results)
        print(f'Recall@{k} = {hits}/{len(results)} ({hits/len(results):.2%})')
    print(search.device_status)
    save(Path(__file__).with_name('retrieval_evaluation.json'),results)
