import json
import os
from datetime import datetime
from netmiko import ConnectHandler

# ==========================================================
# Fonction : parsing du "show ap config general"
# ==========================================================
def parse_ap_config_general(output):
    aps = {}
    current_ap = None

    for line in output.splitlines():
        line = line.strip()

        if line.startswith("Cisco AP Name"):
            current_ap = line.split(":", 1)[1].strip()
            aps[current_ap] = {
                "mac": "UNKNOWN",
                "serial": "UNKNOWN",
                "model": "UNKNOWN"
            }

        elif current_ap:
            if line.startswith("MAC Address"):
                aps[current_ap]["mac"] = line.split(":", 1)[1].strip()
            elif line.startswith("AP Serial Number"):
                aps[current_ap]["serial"] = line.split(":", 1)[1].strip()
            elif line.startswith("AP Model"):
                aps[current_ap]["model"] = line.split(":", 1)[1].strip()

    return aps


# ==========================================================
# Chargement des identifiants
# ==========================================================
with open("credentials.json", "r") as f:
    creds = json.load(f)["controllers"]

# ==========================================================
# Timestamp + dossier + fichier TXT
# ==========================================================
timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
base_dir = f"migration_{timestamp}"
os.makedirs(base_dir, exist_ok=True)

txt_path = os.path.join(base_dir, f"aps_migres_{timestamp}.txt")
txt_file = open(txt_path, mode="w", encoding="utf-8")

# En-tête lisible
txt_file.write("AP_NAME | MAC_ADDRESS | SERIAL_NUMBER | MODEL\n")
txt_file.write("-" * 70 + "\n")

# ==========================================================
# Sélection du contrôleur source
# ==========================================================
print("\n##### Contrôleurs disponibles #####")
for idx, wlc in enumerate(creds, start=1):
    print(f"{idx} - {wlc['name']} ({wlc['ip']})")

src_idx = int(input("\n>> Sélectionner le contrôleur SOURCE (numéro) : ")) - 1
src_wlc = creds[src_idx]

# ==========================================================
# Connexion SSH
# ==========================================================
print(f"\n[INFO] Connexion SSH à {src_wlc['name']} ({src_wlc['ip']})...")
device = {
    "device_type": "cisco_xe",
    "host": src_wlc["ip"],
    "username": src_wlc["username"],
    "password": src_wlc["password"],
}

net_connect = ConnectHandler(**device)
net_connect.enable()

# ==========================================================
# Inventaire AP global
# ==========================================================
print("\n[INFO] Récupération des informations AP (show ap config general)...")
raw_ap_config = net_connect.send_command(
    "show ap config general",
    expect_string=r"#",
    read_timeout=180
)

ap_inventory = parse_ap_config_general(raw_ap_config)
print(f"[INFO] {len(ap_inventory)} AP(s) analysé(s)")

# ==========================================================
# Liste des APs enregistrés
# ==========================================================
print("\n[INFO] Récupération de la liste des APs...")
output = net_connect.send_command("show ap summary")
lines = output.splitlines()
ap_lines = [l for l in lines if l and not l.startswith("AP") and "Registered" in l]
aps = [line.split()[0] for line in ap_lines]

if not aps:
    print("[ERREUR] Aucun AP trouvé.")
    net_connect.disconnect()
    txt_file.close()
    exit()

print(f"\n##### {len(aps)} AP(s) détecté(s) #####")
print(" 0 - TOUS LES APs")
for idx, ap in enumerate(aps, start=1):
    print(f" {idx} - {ap}")

# ==========================================================
# Sélection APs
# ==========================================================
ap_choice = int(input("\n>> Sélectionner un AP (numéro ou 0 pour tous) : "))
selected_aps = aps if ap_choice == 0 else [aps[ap_choice - 1]]

# ==========================================================
# Taille du lot
# ==========================================================
batch_size = int(input("\n>> Taille du lot (ex: 20, 50, 100) : "))

batches = [
    selected_aps[i:i + batch_size]
    for i in range(0, len(selected_aps), batch_size)
]

print(f"\n[INFO] {len(batches)} lot(s) à migrer")

# ==========================================================
# Sélection contrôleur cible
# ==========================================================
print("\n##### Contrôleurs cibles disponibles #####")
for idx, wlc in enumerate(creds, start=1):
    if idx - 1 != src_idx:
        print(f"{idx} - {wlc['name']} ({wlc['ip']})")

dst_idx = int(input("\n>> Sélectionner le contrôleur CIBLE (numéro) : ")) - 1
dst_wlc = creds[dst_idx]

# ==========================================================
# Migration par lots
# ==========================================================
for batch_num, batch in enumerate(batches, start=1):
    print(f"\n===== LOT {batch_num}/{len(batches)} ({len(batch)} APs) =====")

    for ap in batch:
        print(f"\n--- Migration de l'AP : {ap} ---")

        ap_data = ap_inventory.get(ap, {
            "mac": "UNKNOWN",
            "serial": "UNKNOWN",
            "model": "UNKNOWN"
        })

        # Écriture TXT (copier/coller friendly)
        txt_file.write(
            f"{ap} | {ap_data['mac']} | {ap_data['serial']} | {ap_data['model']}\n"
        )

        cmd1 = f"ap name {ap} controller primary {dst_wlc['name']} {dst_wlc['ip']}"
        cmd2 = f"ap name {ap} reset capwap"

        try:
            net_connect.send_command(cmd1)
            net_connect.send_command(cmd2)
            print(f"[OK] {ap} migré")
        except Exception as e:
            print(f"[ERREUR] {ap} : {e}")

    if batch_num < len(batches):
        input("\n⏸️  Appuyez sur Entrée pour lancer le prochain lot...")

# ==========================================================
# Fin
# ==========================================================
txt_file.close()
net_connect.disconnect()

print("\n##### MIGRATION TERMINÉE #####")
print(f"[INFO] Dossier : {base_dir}")
print(f"[INFO] Fichier TXT : {txt_path}")
