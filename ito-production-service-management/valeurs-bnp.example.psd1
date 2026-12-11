# Modele. Sur le poste : copier ce fichier en valeurs-bnp.psd1 a la racine du depot et remplir.
#   Copy-Item .\valeurs-bnp.example.psd1 .\valeurs-bnp.psd1
# Seul valeurs-bnp.psd1 est lu. Il n'est jamais livre, jamais ecrase par une livraison, jamais committe.
# Sans lui, le poste installe les paquets Python depuis internet : si le poste n'a pas internet,
# l'installation echoue et tools\local\lancer-local.ps1 -Diagnostic dit ou ca bloque.
@{
    # Miroir interne des paquets Python (Artifactory). L'adresse se termine par /simple.
    PYPI_MIRROR = 'https://.../simple'
    # Seulement si le miroir n'est joignable qu'a travers un proxy.
    # PIP_PROXY = 'http://proxy:port'
}
