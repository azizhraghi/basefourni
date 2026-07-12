import os
import sys

filepath = r"c:\Users\NBT\OneDrive - AMEX\Google Drive\Travail ACO\ACO NAJD\VIBE CODING\Agent IA Evoriel Frs\connectors\infogreffe.py"

with open(filepath, 'r', encoding='utf-8') as f:
    lines = f.readlines()

new_lines = []
skip = False
for i, line in enumerate(lines):
    if skip:
        if line.strip() == "})":
            skip = False
            continue
        continue

    if "sm2 = siret_pattern_spaced.search(row_text)" in line:
        new_lines.append(line)
        indent = line[:line.find("sm2")]
        new_lines.append(indent + "if sm2:\n")
        new_lines.append(indent + "    siret_val = _normalize_siret(sm2.group(0))\n")
        new_lines.append(indent + "else:\n")
        new_lines.append(indent + "    sm3 = siret_pattern_infogreffe.search(row_text)\n")
        new_lines.append(indent + "    if sm3:\n")
        new_lines.append(indent + "        siret_val = _normalize_siret(sm3.group(0))\n")
        new_lines.append(indent[:-4] + "if siret_val:\n")
        new_lines.append(indent + "    st_etab = \"cessé\" if re.search(r\"ferm|radi|clos\", row_text, re.I) else \"actif\"\n")
        new_lines.append(indent + "    is_siege = bool(re.search(r\"si[eè]ge|principal\", row_text, re.I))\n")
        new_lines.append(indent + "    adr_etab = cols[1].get_text(strip=True) if len(cols) > 1 else None\n")
        new_lines.append(indent + "    etablissements.append({\n")
        new_lines.append(indent + "        \"siret\": siret_val,\n")
        new_lines.append(indent + "        \"adresse\": adr_etab,\n")
        new_lines.append(indent + "        \"est_siege\": is_siege,\n")
        new_lines.append(indent + "        \"type\": \"Principal\" if is_siege else \"Secondaire\",\n")
        new_lines.append(indent + "        \"statut\": st_etab,\n")
        new_lines.append(indent + "        \"date_fermeture\": None,\n")
        new_lines.append(indent + "        \"enseigne\": None,\n")
        new_lines.append(indent + "    })\n")
        skip = True
        continue
    
    # Check if we are at the bad 'if sm2:' line
    if "if sm2:" in line and skip == False and i > 400 and i < 430:
        pass # we handled it in the previous condition. Actually, wait.
    
    if skip == False:
        new_lines.append(line)

with open(filepath, 'w', encoding='utf-8') as f:
    f.writelines(new_lines)

print("File fixed.")
