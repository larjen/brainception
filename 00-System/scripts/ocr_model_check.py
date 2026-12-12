"""Check local Tesseract models; download only with an explicit --allow-download.
The flag needs the owner's permission first. OCR runs do not use this program.
"""
import argparse
import hashlib
import json
from pathlib import Path
import bank_schema
from bank_schema import term  # values and keys in the bank's language
import urllib.request

def ensure(manifest, destination, allow_download=False):
    data=json.loads(Path(manifest).read_text(encoding='utf-8'));destination=Path(destination)
    rows=data['files'] if 'files' in data else data['models']
    results=[]
    for row in rows:
        name=row.get('name') or row['language']+'.traineddata'
        if Path(name).name!=name:raise ValueError('The model name must be a file name')
        target=destination/name
        if target.exists():
            body=target.read_bytes()
        else:
            if not allow_download:raise ValueError('Model missing; downloading needs separate permission and --allow-download: '+name)
            if not row['url'].startswith('https://raw.githubusercontent.com/tesseract-ocr/tessdata_best/'):
                raise ValueError('Unknown model source')
            with urllib.request.urlopen(row['url'],timeout=60) as response:body=response.read()
        if hashlib.sha256(body).hexdigest()!=row['sha256']:raise ValueError('Wrong model hash: '+name)
        if not target.exists():
            destination.mkdir(parents=True,exist_ok=True)
            with target.open('xb') as f:f.write(body)
        results.append({'name':name,'sha256':row['sha256'],'status':term('checked')})
    return results

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('manifest',type=Path);ap.add_argument('destination',type=Path)
    ap.add_argument('--allow-download',action='store_true');args=ap.parse_args()
    print(json.dumps(ensure(args.manifest,args.destination,args.allow_download),ensure_ascii=False,indent=2))
if __name__=='__main__':main()
