"""Interface graphique CustomTKinter pour Avatar Sol.

Point d'entrée : uv run python gui.py

Classes :
    MainWindow    — fenêtre principale (liste photos, contrôles batch)
    SettingsWindow — paramètres calibrables (modale)
    ImageViewer   — visionneuse résultat avec auto-fit et zoom
    PopupBilan    — résumé de fin de traitement (modale)
"""

from __future__ import annotations

import itertools
import os
import shutil
import tempfile
import threading
import time
import tkinter as tk
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Optional

import customtkinter as ctk
from PIL import Image, ImageTk

from avatar_sol.arborescence import (
    lister_images,
    prefixe_pour_racine,
    sous_dossier_avec_prefixe,
)
from avatar_sol.config import Config
from avatar_sol.pipeline import (
    LigneResultat,
    ResultatAnalyse,
    analyser,
    analyser_lot,
    ecrire_csv,
)

ctk.set_appearance_mode("system")
ctk.set_default_color_theme("blue")


# ── Modèle de données ─────────────────────────────────────────────────────────

@dataclass
class PhotoItem:
    chemin: Path
    sous_dossier: Path = Path(".")   # relatif au dossier de sortie
    racine: Optional[Path] = None    # dossier ajouté dont elle provient
    statut: str = "attente"  # "attente" | "en_cours" | "succes" | "echec"
    resultat: Optional[ResultatAnalyse] = None
    frame: Optional[ctk.CTkFrame] = field(default=None, repr=False)
    label_statut: Optional[ctk.CTkLabel] = field(default=None, repr=False)
    selectionne: bool = False


# ── Fenêtre principale ────────────────────────────────────────────────────────

class MainWindow(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Avatar Sol — Analyse de dégradation")
        self.geometry("700x550")
        self.minsize(500, 400)

        self._config = Config()
        self._photos: list[PhotoItem] = []
        # Dossiers ajoutés via « 📁 Dossier », dans l'ordre d'ajout. Distinct
        # de `_prefixes_par_racine` : une racine sans image au premier niveau
        # reste ici après un décochage de « Sous-dossiers », sinon re-cocher
        # la case ne la retrouverait plus.
        self._racines: list[Path] = []
        # racine ajoutée -> préfixe appliqué à ses images (Path(".") si aucun)
        self._prefixes_par_racine: dict[Path, Path] = {}
        self._groupes_replies: set[Path] = set()
        self._chevrons: dict[Path, ctk.CTkLabel] = {}
        self._compteurs: dict[Path, ctk.CTkLabel] = {}
        self._dossier_sortie = Path("output")
        self._annuler = threading.Event()
        self._en_cours = False

        self._construire_ui()

    # ── Construction ─────────────────────────────────────────────────────────

    def _construire_ui(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        # Ligne haute : ajout photos + dossier de sortie
        frame_haut = ctk.CTkFrame(self, fg_color="transparent")
        frame_haut.grid(row=0, column=0, sticky="ew", padx=12, pady=(12, 4))
        frame_haut.grid_columnconfigure(3, weight=1)

        self._btn_ajout_images = ctk.CTkButton(
            frame_haut, text="+ Images", width=100, command=self._ajouter_images
        )
        self._btn_ajout_images.grid(row=0, column=0, padx=(0, 6))
        self._btn_ajout_dossier = ctk.CTkButton(
            frame_haut, text="📁 Dossier", width=100, command=self._ajouter_dossier
        )
        self._btn_ajout_dossier.grid(row=0, column=1, padx=(0, 8))

        self._var_recursif = ctk.BooleanVar(value=True)
        self._case_recursif = ctk.CTkCheckBox(
            frame_haut, text="Sous-dossiers", variable=self._var_recursif,
            checkbox_width=18, checkbox_height=18,
            command=self._sur_bascule_recursif,
        )
        self._case_recursif.grid(row=0, column=2, padx=(0, 12))

        frame_sortie = ctk.CTkFrame(frame_haut, fg_color="transparent")
        frame_sortie.grid(row=0, column=3, sticky="e")
        ctk.CTkLabel(frame_sortie, text="Sortie :").pack(side="left", padx=(0, 6))
        self._label_sortie = ctk.CTkLabel(
            frame_sortie, text=str(self._dossier_sortie), width=180, anchor="w"
        )
        self._label_sortie.pack(side="left", padx=(0, 6))
        self._btn_sortie = ctk.CTkButton(
            frame_sortie, text="📁", width=32, command=self._choisir_sortie
        )
        self._btn_sortie.pack(side="left")

        # Ligne gestion liste
        frame_gestion = ctk.CTkFrame(self, fg_color="transparent")
        frame_gestion.grid(row=1, column=0, sticky="ew", padx=12, pady=4)

        self._btn_suppr_sel = ctk.CTkButton(frame_gestion, text="✕ Supprimer sélection", width=170,
                      fg_color="#c0392b", hover_color="#962d22",
                      command=self._supprimer_selection)
        self._btn_suppr_sel.grid(row=0, column=0, padx=(0, 8))
        self._btn_suppr_tout = ctk.CTkButton(frame_gestion, text="✕✕ Tout supprimer", width=150,
                      fg_color="#c0392b", hover_color="#962d22",
                      command=self._supprimer_tout)
        self._btn_suppr_tout.grid(row=0, column=1)

        # Liste scrollable
        self._liste = ctk.CTkScrollableFrame(self)
        self._liste.grid(row=2, column=0, sticky="nsew", padx=12, pady=4)
        self._liste.grid_columnconfigure(0, weight=1)

        # Ligne basse : paramètres + traiter
        frame_bas = ctk.CTkFrame(self, fg_color="transparent")
        frame_bas.grid(row=3, column=0, sticky="ew", padx=12, pady=(4, 12))
        frame_bas.grid_columnconfigure(1, weight=1)

        self._btn_parametres = ctk.CTkButton(
            frame_bas, text="⚙ Paramètres", width=130,
            command=self._ouvrir_parametres, state="disabled",
        )
        self._btn_parametres.grid(row=0, column=0)

        self._var_ilots = ctk.BooleanVar(value=self._config.corriger_ilots_isoles)
        self._case_ilots = ctk.CTkCheckBox(
            frame_bas, text="Corriger les îlots isolés (terre, débris)",
            variable=self._var_ilots,
            checkbox_width=18, checkbox_height=18,
            command=self._sur_bascule_ilots,
        )
        self._case_ilots.grid(row=0, column=1, sticky="w", padx=12)

        self._var_rejetees = ctk.BooleanVar(value=self._config.traiter_images_rejetees)
        self._case_rejetees = ctk.CTkCheckBox(
            frame_bas, text="Traiter aussi les images rejetées (test)",
            variable=self._var_rejetees,
            checkbox_width=18, checkbox_height=18,
            command=self._sur_bascule_rejetees,
        )
        self._case_rejetees.grid(row=1, column=1, sticky="w", padx=12, pady=(4, 0))

        self._btn_traiter = ctk.CTkButton(
            frame_bas, text="▶ Traiter tout (0)", width=180,
            command=self._basculer_traitement,
        )
        self._btn_traiter.grid(row=0, column=2)

    # ── Gestion des photos ────────────────────────────────────────────────────

    def _ajouter_images(self) -> None:
        chemins = filedialog.askopenfilenames(
            title="Sélectionner des images",
            filetypes=[
                ("Images", "*.jpg *.jpeg *.png *.bmp *.tif *.tiff"),
                ("Tous", "*.*"),
            ],
        )
        if not chemins:
            return
        for c in chemins:
            self._enregistrer_photo(Path(c))
        self._rafraichir_apres_ajout()

    def _ajouter_dossier(self) -> None:
        dossier = filedialog.askdirectory(title="Sélectionner un dossier d'images")
        if not dossier:
            return
        racine = Path(dossier)

        # La racine est mémorisée même si le parcours courant ne rend aucune
        # image : l'utilisateur a désigné ce dossier, et cocher « Sous-dossiers »
        # ensuite doit pouvoir le re-parcourir. Sans cela, choisir un dossier
        # qui n'a d'images que dans ses sous-dossiers, case décochée, rendait
        # la case sans effet.
        if racine not in self._racines:
            self._racines.append(racine)

        images = lister_images(racine, recursif=self._var_recursif.get())
        if not images:
            self._signaler_dossier_sans_image(racine)
            return

        self._enregistrer_racine(racine, images)
        self._rafraichir_apres_ajout()

    def _signaler_dossier_sans_image(self, racine: Path) -> None:
        """Explique un ajout resté sans effet visible.

        Un dossier qui ne contient d'images que dans ses sous-dossiers ne
        produit rien tant que « Sous-dossiers » est décochée : sans message,
        l'ajout semble avoir échoué.
        """
        if not self._var_recursif.get():
            nb_profond = len(lister_images(racine, recursif=True))
            if nb_profond:
                messagebox.showinfo(
                    "Aucune image à ce niveau",
                    f"« {racine.name} » ne contient aucune image directement, "
                    f"mais {nb_profond} dans ses sous-dossiers.\n\n"
                    "Cochez « Sous-dossiers » pour les ajouter.",
                    parent=self,
                )
                return
        messagebox.showinfo(
            "Aucune image",
            f"Aucune image trouvée dans « {racine.name} ».",
            parent=self,
        )

    def _enregistrer_racine(self, racine: Path, images: list[Path]) -> None:
        """Calcule le préfixe de `racine` et enregistre ses images."""
        prefixe = self._prefixe_pour(racine)
        for image in images:
            self._enregistrer_photo(
                image, sous_dossier_avec_prefixe(image, racine, prefixe), racine
            )

    def _sur_bascule_recursif(self) -> None:
        """Re-parcourt les dossiers déjà ajoutés quand la case change d'état.

        Cocher la case fait apparaître les images des sous-dossiers ; la
        décocher les retire, y compris celles déjà traitées — la liste reflète
        toujours l'état de la case. Les fichiers annotés déjà écrits restent
        sur le disque.

        Les images ajoutées une par une via « + Images » ne sont pas
        concernées : elles n'appartiennent à aucune racine.
        """
        if self._en_cours or not self._racines:
            return

        recursif = self._var_recursif.get()
        # On repart des seuls fichiers isolés et on re-parcourt les racines
        # dans leur ordre d'ajout : les préfixes anti-collision restent
        # déterministes, identiques à ce qu'une saisie manuelle produirait.
        anciens = {p.chemin: p for p in self._photos}
        self._photos = [p for p in self._photos if p.racine is None]
        self._prefixes_par_racine = {}

        for racine in self._racines:
            images = lister_images(racine, recursif)
            if images:
                self._enregistrer_racine(racine, images)

        # Une photo déjà présente conserve son statut et son résultat — mais
        # seulement si son emplacement de sortie n'a pas bougé : un préfixe
        # anti-collision recalculé la renverrait ailleurs que son image
        # annotée déjà écrite.
        for photo in self._photos:
            ancienne = anciens.get(photo.chemin)
            if ancienne is None or ancienne is photo:
                continue
            photo.selectionne = ancienne.selectionne
            photo.statut = ancienne.statut
            photo.resultat = ancienne.resultat
            if ancienne.sous_dossier != photo.sous_dossier:
                self._invalider_si_deja_traitee(photo)

        self._reconstruire_liste(self._photos)

    def _prefixe_pour(self, racine: Path) -> Path:
        """Préfixe à appliquer aux images de `racine`, et ré-application.

        Le préfixe — le nom du dossier, suffixé s'il est déjà pris — est
        recalculé à CHAQUE ajout, même si `racine` a déjà reçu un préfixe : un
        homonyme ajouté entre-temps peut l'avoir réservé.

        Quand le préfixe change, il est ré-appliqué ici aux photos déjà
        enregistrées de cette même racine : une racine n'a jamais ses images
        réparties entre deux emplacements de sortie.
        """
        occupes = {p.sous_dossier for p in self._photos if p.racine != racine}
        prefixe = prefixe_pour_racine(
            prefixes_par_racine=self._prefixes_par_racine,
            sous_dossiers_occupes=occupes,
            racine=racine,
        )
        ancien = self._prefixes_par_racine.get(racine)
        self._prefixes_par_racine[racine] = prefixe
        if ancien is not None and ancien != prefixe:
            for photo in self._photos:
                if photo.racine != racine:
                    continue
                photo.sous_dossier = sous_dossier_avec_prefixe(
                    photo.chemin, racine, prefixe
                )
                self._invalider_si_deja_traitee(photo)
        return prefixe

    @staticmethod
    def _invalider_si_deja_traitee(photo: PhotoItem) -> None:
        """Remet en attente une photo dont l'emplacement de sortie a changé.

        Son image annotée a été écrite à l'ancien emplacement et n'y correspond
        plus : sans cela, les sorties d'une même racine se retrouveraient
        réparties entre deux dossiers. Le fichier déjà écrit n'est PAS
        supprimé — effacer des fichiers sans le dire serait pire que laisser
        un orphelin.
        """
        if photo.statut in ("succes", "echec"):
            photo.statut = "attente"
            photo.resultat = None

    def _enregistrer_photo(
        self,
        chemin: Path,
        sous_dossier: Path = Path("."),
        racine: Optional[Path] = None,
    ) -> None:
        """Ajoute une photo au modèle, sans rendre la liste.

        Le rendu est déclenché une seule fois par `_rafraichir_apres_ajout`,
        pour éviter de reconstruire la liste à chaque image d'un gros dossier.
        """
        if any(p.chemin == chemin for p in self._photos):
            return
        self._photos.append(
            PhotoItem(chemin=chemin, sous_dossier=sous_dossier, racine=racine)
        )

    def _rafraichir_apres_ajout(self) -> None:
        self._reconstruire_liste(self._photos)

    def _creer_ligne(self, item: PhotoItem, ligne: int) -> None:
        frame = ctk.CTkFrame(self._liste, fg_color="transparent", height=30)
        frame.grid(row=ligne, column=0, sticky="ew", pady=1)
        frame.grid_columnconfigure(0, weight=1)

        label_nom = ctk.CTkLabel(frame, text=item.chemin.name, anchor="w")
        label_nom.grid(row=0, column=0, sticky="w", padx=(28, 4))

        label_statut = ctk.CTkLabel(frame, text="", width=28)
        label_statut.grid(row=0, column=1, padx=(4, 8))

        item.frame = frame
        item.label_statut = label_statut

        for w in (frame, label_nom, label_statut):
            w.bind("<Button-1>", lambda e, i=item: self._basculer_selection(i))
            w.bind("<Double-Button-1>", lambda e, i=item: self._ouvrir_visionneuse(i))

        # Restaure l'état visuel de sélection après un re-rendu.
        if item.selectionne:
            frame.configure(fg_color="#1f538d")
        # Restaure l'icône de statut après un re-rendu.
        self._peindre_statut(item)

    def _creer_entete(self, cle: Path, nb_membres: int, ligne: int) -> None:
        frame = ctk.CTkFrame(self._liste, fg_color=("#d0d0d0", "#333333"), height=26)
        frame.grid(row=ligne, column=0, sticky="ew", pady=(6, 1))
        frame.grid_columnconfigure(1, weight=1)

        replie = cle in self._groupes_replies
        chevron = ctk.CTkLabel(frame, text="▶" if replie else "▼", width=18)
        chevron.grid(row=0, column=0, padx=(6, 2))
        chevron.bind("<Button-1>", lambda e, c=cle: self._basculer_repli(c))
        self._chevrons[cle] = chevron

        titre = "(fichiers isolés)" if cle == Path(".") else cle.as_posix()
        label_nom = ctk.CTkLabel(
            frame, text=f"{titre}  ({nb_membres})", anchor="w",
            font=ctk.CTkFont(weight="bold"),
        )
        label_nom.grid(row=0, column=1, sticky="w")
        label_nom.bind("<Button-1>", lambda e, c=cle: self._basculer_selection_groupe(c))
        frame.bind("<Button-1>", lambda e, c=cle: self._basculer_selection_groupe(c))

        compteur = ctk.CTkLabel(frame, text="", width=70, anchor="e")
        compteur.grid(row=0, column=2, padx=(4, 8))
        compteur.bind("<Button-1>", lambda e, c=cle: self._basculer_selection_groupe(c))
        self._compteurs[cle] = compteur

    def _basculer_selection(self, item: PhotoItem) -> None:
        item.selectionne = not item.selectionne
        if item.frame:
            item.frame.configure(
                fg_color="#1f538d" if item.selectionne else "transparent"
            )
        self._mettre_a_jour_btn_parametres()

    def _basculer_repli(self, cle: Path) -> None:
        """Replie ou déplie un groupe sans reconstruire la liste."""
        replie = cle not in self._groupes_replies
        if replie:
            self._groupes_replies.add(cle)
        else:
            self._groupes_replies.discard(cle)

        chevron = self._chevrons.get(cle)
        if chevron is not None:
            chevron.configure(text="▶" if replie else "▼")

        for item in self._photos:
            if item.sous_dossier != cle or item.frame is None:
                continue
            if replie:
                item.frame.grid_remove()
            else:
                item.frame.grid()

    def _basculer_selection_groupe(self, cle: Path) -> None:
        """Sélectionne tout le groupe, ou le désélectionne s'il l'était déjà."""
        membres = [p for p in self._photos if p.sous_dossier == cle]
        if not membres:
            return
        nouvelle_valeur = not all(p.selectionne for p in membres)
        for item in membres:
            item.selectionne = nouvelle_valeur
            if item.frame is not None:
                item.frame.configure(
                    fg_color="#1f538d" if nouvelle_valeur else "transparent"
                )
        self._mettre_a_jour_btn_parametres()

    def _supprimer_selection(self) -> None:
        if self._en_cours:
            return
        if not any(p.selectionne for p in self._photos):
            return
        self._reconstruire_liste([p for p in self._photos if not p.selectionne])
        self._elaguer_racines()

    def _supprimer_tout(self) -> None:
        if self._en_cours:
            return
        self._reconstruire_liste([])
        self._elaguer_racines()

    def _elaguer_racines(self) -> None:
        """Oublie les racines dont plus aucune image n'est présente.

        Appelée uniquement sur suppression explicite. Un re-parcours qui vide
        une racine — un dossier sans image à son premier niveau, quand on
        décoche « Sous-dossiers » — doit au contraire la conserver, sinon
        re-cocher la case ne la retrouverait pas.
        """
        restantes = {p.racine for p in self._photos if p.racine is not None}
        self._racines = [r for r in self._racines if r in restantes]

    def _reconstruire_liste(self, nouveaux: list[PhotoItem]) -> None:
        self._photos = list(nouveaux)
        # Une racine dont plus aucune image n'est présente ne doit pas
        # continuer à réserver son préfixe.
        racines_restantes = {p.racine for p in self._photos if p.racine is not None}
        self._prefixes_par_racine = {
            racine: prefixe
            for racine, prefixe in self._prefixes_par_racine.items()
            if racine in racines_restantes
        }
        self._rendre_liste()
        self._mettre_a_jour_bouton_traiter()
        self._mettre_a_jour_btn_parametres()

    def _cle_tri(self, item: PhotoItem) -> tuple:
        """Ordre d'affichage : fichiers isolés d'abord, puis dossiers triés.

        Le tri porte sur `str(sous_dossier)` et non sur le Path lui-même, pour
        un ordre identique quel que soit le séparateur de la plateforme.
        """
        isole = item.sous_dossier == Path(".")
        return (not isole, str(item.sous_dossier), item.chemin.name)

    def _rendre_liste(self) -> None:
        """Reconstruit intégralement la liste depuis `self._photos`.

        Appelée uniquement lors des changements structurels (ajout, suppression).
        Le repli d'un groupe et les mises à jour de statut ne passent pas par ici.
        """
        for w in self._liste.winfo_children():
            w.destroy()
        self._chevrons.clear()
        self._compteurs.clear()
        for item in self._photos:
            item.frame = None
            item.label_statut = None

        ordre = sorted(self._photos, key=self._cle_tri)
        ligne = 0
        for cle, groupe in itertools.groupby(ordre, key=lambda p: p.sous_dossier):
            membres = list(groupe)
            self._creer_entete(cle, len(membres), ligne)
            ligne += 1
            replie = cle in self._groupes_replies
            for item in membres:
                self._creer_ligne(item, ligne)
                if replie and item.frame is not None:
                    item.frame.grid_remove()
                ligne += 1
            self._maj_compteurs_groupe(cle)

    def _choisir_sortie(self) -> None:
        dossier = filedialog.askdirectory(title="Dossier de sortie des images annotées")
        if dossier:
            self._dossier_sortie = Path(dossier)
            texte = str(self._dossier_sortie)
            if len(texte) > 28:
                texte = "..." + texte[-27:]
            self._label_sortie.configure(text=texte)

    def _verrouiller_controles(self, actif: bool) -> None:
        """Active ou désactive tous les contrôles pendant un traitement.

        Seul « Traiter tout » reste utilisable : il devient « Annuler ». Les
        autres contrôles modifieraient la liste que le thread de traitement
        est en train de parcourir.
        """
        etat = "normal" if actif else "disabled"
        for widget in (
            self._btn_ajout_images,
            self._btn_ajout_dossier,
            self._case_recursif,
            self._btn_sortie,
            self._btn_suppr_sel,
            self._btn_suppr_tout,
            self._case_ilots,
            self._case_rejetees,
        ):
            widget.configure(state=etat)
        self._mettre_a_jour_btn_parametres()

    def _mettre_a_jour_btn_parametres(self) -> None:
        if self._en_cours:
            # `_set_statut` appelle cette méthode à chaque image traitée : sans
            # cette garde, sélectionner une photo réussie rouvrirait l'accès
            # aux paramètres en plein lot.
            self._btn_parametres.configure(state="disabled")
            return
        # Une photo rejetée donne aussi accès aux paramètres : c'est là qu'on
        # cherche pourquoi elle a été rejetée.
        actif = any(p.selectionne and p.resultat is not None for p in self._photos)
        self._btn_parametres.configure(state="normal" if actif else "disabled")

    def _mettre_a_jour_bouton_traiter(self) -> None:
        en_attente = sum(1 for p in self._photos if p.statut == "attente")
        if self._en_cours:
            self._btn_traiter.configure(text="⏹ Annuler", state="normal")
        elif en_attente == 0:
            self._btn_traiter.configure(
                text="▶ Traiter tout (0)", state="disabled"
            )
        else:
            self._btn_traiter.configure(
                text=f"▶ Traiter tout ({en_attente})", state="normal"
            )

    # ── Traitement par lot ────────────────────────────────────────────────────

    def _basculer_traitement(self) -> None:
        if self._en_cours:
            self._annuler.set()
        else:
            self._lancer_traitement()

    def _lancer_traitement(self) -> None:
        images_attente = [p for p in self._photos if p.statut == "attente"]
        if not images_attente:
            return
        self._annuler.clear()
        self._en_cours = True
        self._btn_traiter.configure(text="⏹ Annuler")
        self._verrouiller_controles(False)
        threading.Thread(
            target=self._thread_traitement,
            args=(images_attente,),
            daemon=True,
        ).start()

    def _thread_traitement(self, items: list[PhotoItem]) -> None:
        t_debut = time.perf_counter()
        nb_succes = 0
        nb_echecs = 0

        # Plusieurs photos à la fois, une par cœur ; « Annuler » laisse finir
        # celles déjà lancées et ne lance plus les suivantes.
        taches = [(item.chemin, self._dossier_sortie / item.sous_dossier) for item in items]
        lancees: set[int] = set()
        rendues: set[int] = set()

        def au_demarrage(i: int) -> None:
            lancees.add(i)
            self.after(0, self._set_statut, items[i], "en_cours")

        def enregistrer(i: int, resultat: ResultatAnalyse) -> None:
            nonlocal nb_succes, nb_echecs
            rendues.add(i)
            item = items[i]
            item.resultat = resultat
            self.after(0, self._set_statut, item, "succes" if resultat.succes else "echec")
            if resultat.succes:
                nb_succes += 1
            else:
                nb_echecs += 1

        try:
            for i, resultat in analyser_lot(
                taches, self._config, annuler=self._annuler, au_demarrage=au_demarrage,
            ):
                # Après la mort d'un processus, le lot rend aussi les photos
                # jamais lancées : elles restent en attente, relançables.
                if i in lancees:
                    enregistrer(i, resultat)
        except Exception as exc:  # noqa: BLE001 — l'interface ne doit jamais rester figée
            traceback.print_exc()
            # Les photos lancées sans résultat passent en échec ; celles jamais
            # lancées restent en attente et pourront être relancées.
            for i in sorted(lancees - rendues):
                enregistrer(i, ResultatAnalyse(
                    succes=False, erreur=f"Traitement interrompu : {exc}"
                ))
        finally:
            duree_totale = time.perf_counter() - t_debut
            self.after(0, self._fin_traitement, nb_succes, nb_echecs, duree_totale, items)

    _ICONES_STATUT: dict[str, tuple[str, str]] = {
        "attente":   ("",   "gray"),
        "en_cours":  ("⏳", "gray"),
        "succes":    ("✓",  "#2ecc71"),
        "echec":     ("✗",  "#e74c3c"),
    }

    def _peindre_statut(self, item: PhotoItem) -> None:
        if item.label_statut is None:
            return
        texte, couleur = self._ICONES_STATUT.get(item.statut, ("", "gray"))
        item.label_statut.configure(text=texte, text_color=couleur)

    def _set_statut(self, item: PhotoItem, statut: str) -> None:
        item.statut = statut
        self._peindre_statut(item)
        self._maj_compteurs_groupe(item.sous_dossier)
        self._mettre_a_jour_bouton_traiter()
        self._mettre_a_jour_btn_parametres()

    def _maj_compteurs_groupe(self, cle: Path) -> None:
        compteur = self._compteurs.get(cle)
        if compteur is None:
            return
        membres = [p for p in self._photos if p.sous_dossier == cle]
        ok = sum(1 for p in membres if p.statut == "succes")
        ko = sum(1 for p in membres if p.statut == "echec")
        morceaux = []
        if ok:
            morceaux.append(f"✓{ok}")
        if ko:
            morceaux.append(f"✗{ko}")
        compteur.configure(text="  ".join(morceaux))

    def _fin_traitement(
        self,
        nb_succes: int,
        nb_echecs: int,
        duree_totale: float,
        items_traites: list,
    ) -> None:
        self._en_cours = False
        self._verrouiller_controles(True)
        self._mettre_a_jour_bouton_traiter()
        lignes = [
            LigneResultat(
                chemin=item.chemin,
                resultat=item.resultat,
                sous_dossier=item.sous_dossier,
            )
            for item in items_traites
            if item.resultat is not None
        ]
        if lignes:
            chemin_csv = ecrire_csv(self._dossier_sortie, lignes)
            PopupBilan(self, nb_succes, nb_echecs, duree_totale, chemin_csv)
        else:
            PopupBilan(self, nb_succes, nb_echecs, duree_totale)

    # ── Navigation vers les autres fenêtres ──────────────────────────────────

    def _sur_bascule_ilots(self) -> None:
        self._config.corriger_ilots_isoles = self._var_ilots.get()

    def _sur_bascule_rejetees(self) -> None:
        self._config.traiter_images_rejetees = self._var_rejetees.get()

    def _resynchroniser_cases(self) -> None:
        """Recopie dans la fenêtre principale les cases réglées dans Paramètres."""
        self._var_ilots.set(self._config.corriger_ilots_isoles)
        self._var_rejetees.set(self._config.traiter_images_rejetees)

    def _ouvrir_parametres(self) -> None:
        if self._en_cours:
            return
        item = next(
            (p for p in self._photos if p.selectionne and p.resultat is not None),
            None,
        )
        fenetre = SettingsWindow(
            self, self._config,
            photo_item=item,
            dossier_sortie=self._dossier_sortie,
        )
        # Les cases existent aussi dans Paramètres : on resynchronise celles de
        # la fenêtre principale quand Paramètres se ferme.
        fenetre.bind(
            "<Destroy>",
            lambda e: e.widget is fenetre and self._resynchroniser_cases(),
        )

    def _ouvrir_visionneuse(self, item: PhotoItem) -> None:
        # Une photo rejetée a une image `_error` en mode test.
        if item.resultat is not None and item.resultat.chemin_sortie is not None:
            ImageViewer(self, item.resultat)


# ── Popup de bilan ────────────────────────────────────────────────────────────

class PopupBilan(ctk.CTkToplevel):
    def __init__(
        self,
        parent: ctk.CTk,
        nb_succes: int,
        nb_echecs: int,
        duree_totale: float,
        chemin_csv: Optional[Path] = None,
    ) -> None:
        super().__init__(parent)
        self.title("Bilan du traitement")
        self.geometry("320x260" if chemin_csv else "320x230")
        self.resizable(False, False)
        self.grab_set()
        self.lift()
        self.focus_force()

        nb_traite = nb_succes + nb_echecs
        moy_ms = 1000.0 * duree_totale / nb_traite if nb_traite else 0.0

        ctk.CTkLabel(
            self, text="Traitement terminé",
            font=ctk.CTkFont(size=18, weight="bold"),
        ).pack(pady=(24, 14))
        ctk.CTkLabel(self, text=f"✓  Succès     : {nb_succes}").pack()
        ctk.CTkLabel(self, text=f"✗  Échecs     : {nb_echecs}").pack()
        ctk.CTkLabel(self, text=f"Durée tot. : {duree_totale:.1f} s").pack(pady=(4, 0))
        ctk.CTkLabel(self, text=f"Moy/image  : {moy_ms:.0f} ms").pack(pady=(0, 8))
        if chemin_csv:
            ctk.CTkLabel(
                self,
                text=f"CSV : {chemin_csv.name}",
                font=ctk.CTkFont(size=11),
                text_color="gray",
            ).pack(pady=(0, 10))
        ctk.CTkButton(self, text="Fermer", command=self.destroy).pack(pady=(0, 4))


# ── Fenêtre paramètres ────────────────────────────────────────────────────────

class SettingsWindow(ctk.CTkToplevel):
    # (attr, libellé, vmin, vmax, pas, format d'affichage)
    PARAMS: list[tuple[str, str, float, float, float, str]] = [
        # Segmentation
        ("tolerance_teinte_fond",    "Tolérance teinte fond",     1,    90,    1,    "{:.0f}"),
        ("saturation_min_fond",      "Saturation min fond",       0,   255,    1,    "{:.0f}"),
        ("valeur_min_fond",          "Valeur min fond",           0,   255,    1,    "{:.0f}"),
        ("ratio_masque_max_accepte",  "Ratio masque max",          0.20,  0.95, 0.05, "{:.2f}"),
        # Recalage
        ("iou_min_acceptable",       "IoU min acceptable",        0.5,  0.99,  0.01, "{:.2f}"),
        ("taille_recalage_px",       "Taille recalage (px)",      128, 1024,   64,   "{:.0f}"),
        # Visualisation
        ("alpha_overlay",            "Alpha overlay",             0.0,   1.0,  0.05, "{:.2f}"),
    ]
    SECTIONS: dict[str, str] = {
        "tolerance_teinte_fond": "Segmentation",
        "iou_min_acceptable":    "Recalage",
        "alpha_overlay":         "Visualisation",
    }
    # Réglages affichés dans la section « Verdict », après le recalage.
    PARAMS_VERDICT: list[tuple[str, str, float, float, float, str]] = [
        ("erosion_cellules_px",      "Érosion cellules (px modèle)", 0, 100,  1,    "{:.0f}"),
        ("largeur_bande_fine_px",    "Bandes fines (px modèle)",     0, 100,  1,    "{:.0f}"),
    ]

    def __init__(
        self,
        parent: ctk.CTk,
        config: Config,
        photo_item: Optional[PhotoItem] = None,
        dossier_sortie: Optional[Path] = None,
    ) -> None:
        super().__init__(parent)
        self._config = config
        self._defauts = Config()
        self._vars: dict[str, ctk.DoubleVar] = {}
        # Pour chaque curseur : sa case de saisie et ses bornes, relues avant
        # usage (voir `_valider_saisies`).
        self._saisies: dict[str, tuple[ctk.CTkEntry, float, float]] = {}
        self._photo_item = photo_item
        self._dossier_sortie = dossier_sortie
        # Sans image annotée (photo rejetée hors mode test), on montre la photo.
        self._image_originale_path: Optional[Path] = (
            (photo_item.resultat.chemin_sortie or photo_item.chemin)
            if photo_item and photo_item.resultat
            else None
        )
        self._test_resultat: Optional[ResultatAnalyse] = None
        self._temp_result_path: Optional[Path] = None
        self._canvas: Optional[tk.Canvas] = None
        self._photo_ref: Optional[ImageTk.PhotoImage] = None
        self._resize_after_id: Optional[str] = None
        self._btn_test: Optional[ctk.CTkButton] = None
        self._btn_finaliser: Optional[ctk.CTkButton] = None

        self.grab_set()
        self.lift()
        self.focus_force()
        self.protocol("WM_DELETE_WINDOW", self._fermer)

        if photo_item is not None:
            self._titre = f"Paramètres — {photo_item.chemin.name}"
            self.title(self._titre)
            self.geometry("1100x640")
            self.resizable(True, True)
            self._construire_ui_large()
        else:
            self.title("Paramètres de traitement")
            self.geometry("460x540")
            self.resizable(False, True)
            self._construire_ui_etroit()

    # ── Construction ─────────────────────────────────────────────────────────

    def _construire_params_frame(self, parent: ctk.CTkScrollableFrame) -> int:
        """Peuple le frame scrollable des paramètres (commun aux deux modes)."""
        parent.grid_columnconfigure(1, weight=1)
        section_courante: str | None = None
        row = 0
        for attr, libelle, vmin, vmax, pas, fmt in self.PARAMS:
            section = self.SECTIONS.get(attr)
            if section and section != section_courante:
                ctk.CTkLabel(
                    parent, text=section,
                    font=ctk.CTkFont(weight="bold"),
                ).grid(row=row, column=0, columnspan=3, sticky="w",
                       pady=(12, 2), padx=4)
                section_courante = section
                row += 1
            self._ajouter_curseur(parent, row, attr, libelle, vmin, vmax, pas, fmt)
            row += 1

        ctk.CTkLabel(
            parent, text="Verdict", font=ctk.CTkFont(weight="bold"),
        ).grid(row=row, column=0, columnspan=3, sticky="w", pady=(12, 2), padx=4)
        row += 1
        for attr, libelle, vmin, vmax, pas, fmt in self.PARAMS_VERDICT:
            self._ajouter_curseur(parent, row, attr, libelle, vmin, vmax, pas, fmt)
            row += 1
        self._var_par_cellule = ctk.BooleanVar(value=self._config.taux_par_cellule)
        ctk.CTkCheckBox(
            parent, text="Taux par cellule (trous centraux, si érosion > 0)",
            variable=self._var_par_cellule,
            checkbox_width=18, checkbox_height=18,
        ).grid(row=row, column=0, columnspan=3, sticky="w", padx=4, pady=2)
        row += 1
        self._var_ilots = ctk.BooleanVar(value=self._config.corriger_ilots_isoles)
        ctk.CTkCheckBox(
            parent, text="Corriger les îlots isolés (terre, débris)",
            variable=self._var_ilots,
            checkbox_width=18, checkbox_height=18,
        ).grid(row=row, column=0, columnspan=3, sticky="w", padx=4, pady=2)
        row += 1
        self._var_rejetees = ctk.BooleanVar(value=self._config.traiter_images_rejetees)
        ctk.CTkCheckBox(
            parent, text="Traiter aussi les images rejetées (test)",
            variable=self._var_rejetees,
            checkbox_width=18, checkbox_height=18,
        ).grid(row=row, column=0, columnspan=3, sticky="w", padx=4, pady=2)
        return row + 1

    def _ajouter_curseur(
        self,
        parent: ctk.CTkScrollableFrame,
        row: int,
        attr: str,
        libelle: str,
        vmin: float,
        vmax: float,
        pas: float,
        fmt: str,
    ) -> None:
        """Ligne libellé + curseur + saisie liée à `self._config.<attr>`."""
        val_initiale = float(getattr(self._config, attr))
        var = ctk.DoubleVar(value=val_initiale)
        self._vars[attr] = var
        ctk.CTkLabel(parent, text=libelle, anchor="w").grid(
            row=row, column=0, sticky="w", padx=(4, 8), pady=2
        )
        nb_steps = max(1, int(round((vmax - vmin) / pas)))
        slider = ctk.CTkSlider(
            parent, from_=vmin, to=vmax,
            variable=var, number_of_steps=nb_steps,
        )
        slider.grid(row=row, column=1, sticky="ew", padx=4, pady=2)
        entry = ctk.CTkEntry(parent, width=64, justify="center")
        entry.insert(0, fmt.format(val_initiale))
        entry.grid(row=row, column=2, padx=(4, 4), pady=2)
        self._lier_slider_entry(var, entry, fmt, vmin, vmax)
        self._saisies[attr] = (entry, vmin, vmax)

    def _valider_saisies(self) -> None:
        """Reporte dans les curseurs les valeurs tapées et pas encore validées.

        Une case n'est validée que par Entrée ou une perte de focus. Or cliquer
        sur « ▶ Test » ou « Fermer » ne retire pas le focus à la case : sans
        cette relecture, la valeur affichée était ignorée et l'analyse partait
        avec l'ancienne.
        """
        for attr, (entry, vmin, vmax) in self._saisies.items():
            try:
                self._vars[attr].set(max(vmin, min(vmax, float(entry.get()))))
            except ValueError:
                pass

    def _construire_ui_etroit(self) -> None:
        """Layout pack existant — mode sans preview."""
        scroll = ctk.CTkScrollableFrame(self)
        scroll.pack(fill="both", expand=True, padx=12, pady=(12, 4))
        self._construire_params_frame(scroll)
        frame_bas = ctk.CTkFrame(self, fg_color="transparent")
        frame_bas.pack(fill="x", padx=12, pady=(4, 12))
        ctk.CTkButton(frame_bas, text="Réinitialiser", width=130,
                      command=self._reinitialiser).pack(side="left")
        ctk.CTkButton(frame_bas, text="Fermer", width=100,
                      command=self._fermer).pack(side="right")

    def _construire_ui_large(self) -> None:
        """Layout grid 2 colonnes — mode preview avec image à gauche."""
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, minsize=460, weight=0)

        self._canvas = tk.Canvas(self, bg="#2b2b2b", highlightthickness=0)
        self._canvas.grid(row=0, column=0, sticky="nsew", padx=(8, 4), pady=(8, 0))
        self._canvas.bind("<Configure>", self._on_resize)

        scroll = ctk.CTkScrollableFrame(self, width=460)
        scroll.grid(row=0, column=1, sticky="nsew", padx=(4, 8), pady=(8, 0))
        next_row = self._construire_params_frame(scroll)

        # Séparateur visuel
        ctk.CTkFrame(scroll, height=2, fg_color="gray30").grid(
            row=next_row, column=0, columnspan=3, sticky="ew", pady=(12, 4), padx=4
        )

        # Boutons Test / Finaliser dans le scroll, sous les sliders
        frame_actions = ctk.CTkFrame(scroll, fg_color="transparent")
        frame_actions.grid(row=next_row + 1, column=0, columnspan=3,
                           sticky="ew", padx=4, pady=(0, 8))
        self._btn_test = ctk.CTkButton(
            frame_actions, text="▶ Test", width=100,
            command=self._lancer_test,
        )
        self._btn_test.pack(side="left", padx=(0, 6))
        self._btn_finaliser = ctk.CTkButton(
            frame_actions, text="Finaliser", width=110,
            command=self._finaliser, state="disabled",
        )
        self._btn_finaliser.pack(side="right")

        # Barre basse : Réinitialiser + Fermer uniquement
        frame_bas = ctk.CTkFrame(self, fg_color="transparent")
        frame_bas.grid(row=1, column=0, columnspan=2, sticky="ew",
                       padx=8, pady=(4, 8))
        ctk.CTkButton(frame_bas, text="Réinitialiser", width=130,
                      command=self._reinitialiser).pack(side="left")
        ctk.CTkButton(frame_bas, text="Fermer", width=100,
                      command=self._fermer).pack(side="right")

        if self._image_originale_path:
            self.after(100, lambda: self._afficher_image(self._image_originale_path))

    # ── Affichage image ───────────────────────────────────────────────────────

    def _afficher_image(self, path: Path) -> None:
        if self._canvas is None or path is None or not path.exists():
            return
        cw = self._canvas.winfo_width()
        ch = self._canvas.winfo_height()
        if cw < 2 or ch < 2:
            self.after(50, lambda: self._afficher_image(path))
            return
        with Image.open(str(path)) as img:
            iw, ih = img.size
            facteur = min(cw / iw, ch / ih)
            nw = max(1, int(iw * facteur))
            nh = max(1, int(ih * facteur))
            img_redim = img.resize((nw, nh), Image.LANCZOS)
        self._photo_ref = ImageTk.PhotoImage(img_redim)
        self._canvas.delete("all")
        self._canvas.create_image(0, 0, anchor="nw", image=self._photo_ref)
        self._canvas.configure(scrollregion=(0, 0, nw, nh))

    def _afficher_image_courante(self) -> None:
        path = self._temp_result_path or self._image_originale_path
        if path:
            self._afficher_image(path)

    def _on_resize(self, event: object) -> None:
        if self._resize_after_id:
            self.after_cancel(self._resize_after_id)
        self._resize_after_id = self.after(80, self._afficher_image_courante)

    # ── Logique Test / Finaliser ──────────────────────────────────────────────

    def _config_test(self) -> Config:
        """Construit un Config depuis les sliders sans modifier self._config."""
        self._valider_saisies()
        c = Config()
        for attr, _, _, _, _, _ in self.PARAMS + self.PARAMS_VERDICT:
            if attr not in self._vars:
                continue
            val = self._vars[attr].get()
            if isinstance(getattr(c, attr), int):
                val = int(round(val))
            setattr(c, attr, val)
        c.taux_par_cellule = self._var_par_cellule.get()
        c.corriger_ilots_isoles = self._var_ilots.get()
        c.traiter_images_rejetees = self._var_rejetees.get()
        return c

    def _lancer_test(self) -> None:
        if self._btn_test:
            self._btn_test.configure(state="disabled", text="⏳ En cours...")
        if self._btn_finaliser:
            self._btn_finaliser.configure(state="disabled")
        threading.Thread(target=self._thread_test, daemon=True).start()

    def _thread_test(self) -> None:
        temp_dir = Path(tempfile.gettempdir()) / "avatar_sol_preview"
        config_test = self._config_test()
        try:
            resultat = analyser(self._photo_item.chemin, temp_dir, config_test)
        except Exception as exc:
            resultat = ResultatAnalyse(succes=False, erreur=str(exc))
        self.after(0, self._fin_test, resultat)

    def _fin_test(self, resultat: ResultatAnalyse) -> None:
        if self._btn_test:
            self._btn_test.configure(state="normal", text="▶ Test")
        if resultat.chemin_sortie is not None:
            # Réussi, ou rejeté mais annoté en mode test (image `_error`).
            self._test_resultat = resultat
            self._temp_result_path = resultat.chemin_sortie
            self._afficher_image_courante()
            self.title(
                self._titre if resultat.succes
                else f"{self._titre} — rejetée : {resultat.erreur}"
            )
            # On ne finalise que des réglages qui font accepter la photo.
            if self._btn_finaliser:
                self._btn_finaliser.configure(
                    state="normal" if resultat.succes else "disabled"
                )
        else:
            if self._canvas:
                cw = self._canvas.winfo_width()
                ch = self._canvas.winfo_height()
                self._canvas.delete("all")
                self._canvas.create_text(
                    cw // 2, ch // 2,
                    text=f"Échec : {resultat.erreur}",
                    fill="#e74c3c",
                    font=("Arial", 12),
                    width=max(1, cw - 20),
                    anchor="center",
                )

    def _finaliser(self) -> None:
        if not self._test_resultat or not self._temp_result_path:
            return
        if not self._dossier_sortie or not self._photo_item:
            return
        dest = (
            self._dossier_sortie
            / self._photo_item.sous_dossier
            / f"{self._photo_item.chemin.stem}_annote{self._photo_item.chemin.suffix}"
        )
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(self._temp_result_path), str(dest))
        self._test_resultat.chemin_sortie = dest
        self._photo_item.resultat = self._test_resultat
        # Une photo rejetée au traitement peut être acceptée avec ces réglages.
        self.master._set_statut(self._photo_item, "succes")
        self._fermer()

    # ── Paramètres ────────────────────────────────────────────────────────────

    def _lier_slider_entry(
        self,
        var: ctk.DoubleVar,
        entry: ctk.CTkEntry,
        fmt: str,
        vmin: float,
        vmax: float,
    ) -> None:
        def on_slider_change(*_: object) -> None:
            entry.delete(0, "end")
            entry.insert(0, fmt.format(var.get()))

        def on_entry_validate(event: object) -> None:
            try:
                val = float(entry.get())
                var.set(max(vmin, min(vmax, val)))
            except ValueError:
                pass

        var.trace_add("write", on_slider_change)
        entry.bind("<Return>", on_entry_validate)
        entry.bind("<FocusOut>", on_entry_validate)

    def _reinitialiser(self) -> None:
        for attr, _, _, _, _, fmt in self.PARAMS + self.PARAMS_VERDICT:
            val = float(getattr(self._defauts, attr))
            if attr in self._vars:
                self._vars[attr].set(val)
        self._var_par_cellule.set(self._defauts.taux_par_cellule)
        self._var_ilots.set(self._defauts.corriger_ilots_isoles)
        self._var_rejetees.set(self._defauts.traiter_images_rejetees)
        self._test_resultat = None
        self._temp_result_path = None
        if self._image_originale_path:
            self._afficher_image(self._image_originale_path)
        if self._btn_finaliser:
            self._btn_finaliser.configure(state="disabled")

    def _fermer(self) -> None:
        self._valider_saisies()
        for attr, _, _, _, _, _ in self.PARAMS + self.PARAMS_VERDICT:
            if attr not in self._vars:
                continue
            val = self._vars[attr].get()
            if isinstance(getattr(self._config, attr), int):
                val = int(round(val))
            setattr(self._config, attr, val)
        self._config.taux_par_cellule = self._var_par_cellule.get()
        self._config.corriger_ilots_isoles = self._var_ilots.get()
        self._config.traiter_images_rejetees = self._var_rejetees.get()
        self.destroy()


# ── Visionneuse d'image résultat ──────────────────────────────────────────────

class ImageViewer(ctk.CTkToplevel):
    NIVEAUX_ZOOM = [0.25, 0.5, 0.75, 1.0, 1.5, 2.0]

    def __init__(self, parent: ctk.CTk, resultat: ResultatAnalyse) -> None:
        super().__init__(parent)
        nom = resultat.chemin_sortie.name if resultat.chemin_sortie else "résultat"
        self.title(f"Résultat : {nom}")
        self.geometry("960x640")

        self._resultat = resultat
        self._image_pil = Image.open(str(resultat.chemin_sortie))
        self._zoom_index: int | None = None  # None = mode auto-fit
        self._photo_ref: ImageTk.PhotoImage | None = None  # évite le GC

        self._construire_ui()
        self.bind("<Configure>", self._on_resize)
        self.after(100, self._afficher_image)

    def _construire_ui(self) -> None:
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        # Canvas standard tkinter pour l'affichage image + scroll
        self._canvas = tk.Canvas(self, bg="#2b2b2b", highlightthickness=0)
        self._canvas.grid(row=0, column=0, sticky="nsew")

        sb_v = tk.Scrollbar(self, orient="vertical", command=self._canvas.yview)
        sb_v.grid(row=0, column=1, sticky="ns")
        sb_h = tk.Scrollbar(self, orient="horizontal", command=self._canvas.xview)
        sb_h.grid(row=1, column=0, sticky="ew")
        self._canvas.configure(
            yscrollcommand=sb_v.set, xscrollcommand=sb_h.set
        )

        # Barre de bas
        frame_bas = ctk.CTkFrame(self, fg_color="transparent")
        frame_bas.grid(row=2, column=0, columnspan=2, sticky="ew", padx=8, pady=6)

        stats_parts = []
        if self._resultat.pourcentage_cellules is not None:
            stats_parts.append(
                f"{self._resultat.pourcentage_cellules:.1f}% disparu"
            )
        if not self._resultat.succes and self._resultat.erreur:
            stats_parts.append(f"Rejetée : {self._resultat.erreur}")
        ctk.CTkLabel(frame_bas, text="   |   ".join(stats_parts)).pack(side="left")

        frame_zoom = ctk.CTkFrame(frame_bas, fg_color="transparent")
        frame_zoom.pack(side="right", padx=(0, 8))

        ctk.CTkButton(frame_zoom, text="-", width=32,
                      command=self._zoom_moins).pack(side="left", padx=2)
        ctk.CTkButton(frame_zoom, text="⤢ Ajuster", width=90,
                      command=self._mode_auto_fit).pack(side="left", padx=2)
        ctk.CTkButton(frame_zoom, text="+", width=32,
                      command=self._zoom_plus).pack(side="left", padx=2)

        ctk.CTkButton(
            frame_bas, text="📁 Ouvrir dossier",
            command=self._ouvrir_dossier,
        ).pack(side="right", padx=(0, 8))

    def _afficher_image(self, facteur: float | None = None) -> None:
        if facteur is None:
            cw = self._canvas.winfo_width()
            ch = self._canvas.winfo_height()
            if cw < 2 or ch < 2:
                self.after(50, self._afficher_image)
                return
            iw, ih = self._image_pil.size
            facteur = min(cw / iw, ch / ih)

        nw = max(1, int(self._image_pil.width * facteur))
        nh = max(1, int(self._image_pil.height * facteur))
        img_redim = self._image_pil.resize((nw, nh), Image.LANCZOS)
        self._photo_ref = ImageTk.PhotoImage(img_redim)

        self._canvas.delete("all")
        self._canvas.create_image(0, 0, anchor="nw", image=self._photo_ref)
        self._canvas.configure(scrollregion=(0, 0, nw, nh))

    def _on_resize(self, event: object) -> None:
        if self._zoom_index is None:
            if hasattr(self, "_resize_after_id"):
                self.after_cancel(self._resize_after_id)
            self._resize_after_id = self.after(80, self._afficher_image)

    def _zoom_moins(self) -> None:
        idx = self._index_zoom_courant()
        self._zoom_index = max(0, idx - 1)
        self._afficher_image(self.NIVEAUX_ZOOM[self._zoom_index])

    def _zoom_plus(self) -> None:
        idx = self._index_zoom_courant()
        self._zoom_index = min(len(self.NIVEAUX_ZOOM) - 1, idx + 1)
        self._afficher_image(self.NIVEAUX_ZOOM[self._zoom_index])

    def _index_zoom_courant(self) -> int:
        if self._zoom_index is not None:
            return self._zoom_index
        cw = self._canvas.winfo_width()
        ch = self._canvas.winfo_height()
        iw, ih = self._image_pil.size
        f = min(cw / iw, ch / ih) if cw > 1 and ch > 1 else 1.0
        dists = [abs(z - f) for z in self.NIVEAUX_ZOOM]
        return dists.index(min(dists))

    def _mode_auto_fit(self) -> None:
        self._zoom_index = None
        self._afficher_image()

    def _ouvrir_dossier(self) -> None:
        if self._resultat.chemin_sortie:
            os.startfile(str(self._resultat.chemin_sortie.parent))


# ── Point d'entrée ────────────────────────────────────────────────────────────

if __name__ == "__main__":
    app = MainWindow()
    app.mainloop()
