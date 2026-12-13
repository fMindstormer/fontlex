#!/bin/sh
# Download what french/genders/learn.py learns from and evaluate.py scores on
# (none of it is in the repository):
#   DIR/lexique/Lexique383.tsv       Lexique 3.83 (CC BY-SA 4.0), www.lexique.org
#   DIR/gsd/fr_gsd-ud-*.conllu       Universal Dependencies French GSD r2.19 (CC BY-SA 4.0): train, dev, test
#   DIR/pud/fr_pud-ud-test.conllu    Universal Dependencies French PUD r2.19 (CC BY-SA 3.0)
#
#   french/genders/fetch_data.sh french/data
set -e
dir=${1:?usage: fetch_data.sh DIR}
ud=https://raw.githubusercontent.com/UniversalDependencies
mkdir -p "$dir/lexique" "$dir/gsd" "$dir/pud"
curl -fsSL -o "$dir/lexique/Lexique383.tsv" https://www.lexique.org/databases/Lexique383/Lexique383.tsv
for f in train dev test; do
    curl -fsSL -o "$dir/gsd/fr_gsd-ud-$f.conllu" "$ud/UD_French-GSD/r2.19/fr_gsd-ud-$f.conllu"
done
curl -fsSL -o "$dir/pud/fr_pud-ud-test.conllu" "$ud/UD_French-PUD/r2.19/fr_pud-ud-test.conllu"
ls -l "$dir"/lexique "$dir"/gsd "$dir"/pud
