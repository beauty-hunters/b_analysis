"""
Script for the raw-yield extraction of B mesons
"""

import argparse
import os
os.environ["CUDA_VISIBLE_DEVICES"] = ""  # pylint: disable=wrong-import-position
import sys
sys.path.append('utils') # pylint: disable=wrong-import-position

import numpy as np
import pandas as pd
import uproot
import yaml
from hist import Hist
from matplotlib.offsetbox import AnchoredText
# import zfit
import pdg
from flarefly import F2MassFitter, DataHandler
from df_utils import remove_duplicates # pylint: disable=import-error

def create_hist(pt_lims, contents, errors, label_pt=r"$p_\mathrm{T}~(\mathrm{GeV}/c)$"):
    """
    Helper method to create histogram

    Parameters
    ----------

    - pt_lims (list): list of pt limits
    - contents (list): histogram contents
    - errors (list): histogram errors
    - label_pt (str): label for x axis

    Returns
    ----------
    - histogram (hist.Hist)

    """

    pt_cent = [(pt_min+pt_max)/2 for pt_min, pt_max in zip(pt_lims[:-1], pt_lims[1:])]
    histo = Hist.new.Var(pt_lims, name="x", label=label_pt).Weight()
    histo.fill(pt_cent, weight=contents)
    histo.view(flow=False).variance = np.array(errors)**2

    return histo


# pylint: disable=too-many-arguments
def add_info_on_canvas(axs, loc, system, energy, pt_min, pt_max, fitter=None):
    """
    Helper method to add text on flarefly mass fit plot

    Parameters
    ----------
    - axs: matplotlib.figure.Axis
        Axis instance of the mass fit figure

    - loc: str
        Location of the info on the figure

    - system: str
        System (pp, MC pp)

    - pt_min: float
        Minimum pT value in the pT range

    - pt_max: float
        Maximum pT value in the pT range

    - fitter: F2MassFitter
        Fitter instance allowing to access chi2 and ndf if wanted
    """
    xspace = " "
    text = xspace
    if fitter is not None:
        chi2 = fitter.get_chi2()
        ndf = fitter.get_ndf()
        text += fr"$\chi^2 / \mathrm{{ndf}} =${chi2:.2f} / {ndf} $\simeq$ {chi2/ndf:.2f}""\n"

    text += "\n\n"
    text += xspace + system + ", " + fr"$\sqrt{{s}} = {energy}$ TeV" + "\n"
    text += xspace + fr"{pt_min:.1f} < $p_{{\mathrm{{T}}}}$ < {pt_max:.1f} GeV/$c$, $|y|$ < 0.8""\n"

    anchored_text = AnchoredText(text, loc=loc, frameon=False)
    axs.add_artist(anchored_text)


def set_comb_bkg_initpars(fitter, ibkg, bkg_func):
    """
    Set the initial parameters of the combinatorial background, only for the
    parameters defined for the chosen function (flarefly raises otherwise)

    Parameters
    ----------

    - fitter (F2MassFitter): fitter instance
    - ibkg (int): index of the combinatorial-background pdf
    - bkg_func (str): name of the combinatorial-background function
    """
    if bkg_func in ("expo", "expopow"):
        fitter.set_background_initpar(ibkg, "lam", -1.2, limits=[-10., 10.])
    elif bkg_func.startswith("chebpol"):
        order = int(bkg_func.replace("chebpol", ""))
        if order >= 1:
            fitter.set_background_initpar(ibkg, "c1", -0.05, limits=[-0.2, 0.2])
        if order >= 2:
            fitter.set_background_initpar(ibkg, "c2", 0.008, limits=[-0.05, 0.05])


def get_sweights_df(fitter, df, mass_limits):
    """
    Get the sweights of a fit as a DataFrame indexed like the fitted candidates

    Parameters
    ----------

    - fitter (F2MassFitter): fitter after the fit
    - df (pandas.DataFrame): candidates given to the fitter
    - mass_limits (list): mass limits of the fit, candidates outside are dropped by zfit
    """
    df_in_range = df.query(f"{mass_limits[0]} <= fM <= {mass_limits[1]}")
    sweights = pd.DataFrame({name: np.asarray(sw) for name, sw in fitter.get_sweights().items()})
    assert len(sweights) == len(df_in_range), \
        f"{len(sweights)} sweights for {len(df_in_range)} candidates in the fit range"
    sweights.index = df_in_range.index
    return sweights


def fit(config_file): # pylint: disable=too-many-locals,too-many-statements, too-many-branches
    """
    Main function for fitting

    Parameters
    ----------

    - config_file (string): config file name
    """

    with open(config_file, "r") as yml_cfg:  # pylint: disable=unspecified-encoding
        cfg = yaml.load(yml_cfg, yaml.FullLoader)

    with open(cfg["cutset_file_name"], "r") as yml_cfg:  # pylint: disable=unspecified-encoding
        cut_set = yaml.load(yml_cfg, yaml.FullLoader)

    # it does not work with recent zfit versions
    # zfit.run.set_cpus_explicit(
    #     intra=cfg['zfit_n_cpus']['intra'],
    #     inter=cfg['zfit_n_cpus']['inter'],
    # )

    pdg_api = pdg.connect()
    particle = cfg["particle"]
    pdg_mass = -1
    decay_channel = ""
    particle_name = ""
    flag_mc_signal = 1
    flag_mc_match_rec = -999
    flag_mc_b_to_dk = -999

    if particle == "Bplus":
        pdg_mass = pdg_api.get_particle_by_mcid(521).mass
        decay_channel = r"J/\psi K^{\plus}" if cfg["decaytojpsi"] else r"\overline{D}^{0} \pi^{\plus}"
        particle_name = "B^{+}"
        flag_mc_signal = 4 if cfg["decaytojpsi"] else 1
        flag_mc_match_rec = 7 # prd = partly reco decays
        flag_mc_b_to_dk = 2
    elif particle == "B0":
        pdg_mass = pdg_api.get_particle_by_mcid(511).mass
        decay_channel = r"J/\psi K*^{0}" if cfg["decaytojpsi"] else r"D^{-} \pi^{\plus}"
        particle_name = "B^{0}"
        flag_mc_match_rec = 7 if cfg["decaytojpsi"] else 32 # prd = partly reco decays
        flag_mc_b_to_dk = 8
    elif particle == "Bs":
        pdg_mass = pdg_api.get_particle_by_mcid(531).mass
        decay_channel = r"J/\psi \phi" if cfg["decaytojpsi"] else r"D_{s}^{-} \pi^{\plus}"
        particle_name = "B_{s}^{0}"
        flag_mc_signal = 2 if cfg["decaytojpsi"] else 1
        flag_mc_match_rec = 7 # prd = partly reco decays
        flag_mc_b_to_dk = 2
    elif particle == "Lb0":
        pdg_mass = pdg_api.get_particle_by_mcid(5122).mass
        decay_channel = r"J/\psi pK" if cfg["decaytojpsi"] else r"\Lambda_{c}^{+} \pi^{-}"
        particle_name = r"\Lambda_{b}^{0}"
        flag_mc_signal = 2 if cfg["decaytojpsi"] else 1
        flag_mc_match_rec = 8 # prd = partly reco decays

    if cfg["decaytojpsi"] and "fit_delta_mass_jpsi" in cfg["fit_configs"] and cfg["fit_configs"]["fit_delta_mass_jpsi"]:
        pdg_mass = pdg_mass - pdg_api.get_particle_by_mcid(443).mass

    pt_mins = cut_set["pt"]["mins"]
    pt_maxs = cut_set["pt"]["maxs"]
    pt_lims = pt_mins.copy()
    pt_lims.append(pt_maxs[-1])
    selection_string = ""
    for ipt, (pt_min, pt_max) in enumerate(zip(pt_mins, pt_maxs)):
        cuts =  [k for k in cut_set.keys() if k != "pt"]
        if ipt == 0:
            selection_string += f"({pt_min} < fPt < {pt_max} "
        else:
            selection_string += f") or ({pt_min} < fPt < {pt_max} "
        for cut in cuts:
            if cut == "fNSigTpcElVeto":
                nsig_sum = "sqrt(fNSigTpcElJpsiDauNeg**2 + fNSigTpcElJpsiDauPos**2)"
                selection_string += f" and {cut_set[cut]['mins'][ipt]} < {nsig_sum} < {cut_set[cut]['maxs'][ipt]}"
            elif cut == "fNSigTpcElReflVeto":
                nsig_sum = f"sqrt((fNSigTpcElJpsiDauNeg-{cut_set[cut]['means'][ipt]})**2 + fNSigTpcElJpsiDauPos**2)"
                selection_string += f" and {cut_set[cut]['mins'][ipt]} < {nsig_sum} < {cut_set[cut]['maxs'][ipt]}"
                nsig_sum = f"sqrt(fNSigTpcElJpsiDauNeg**2 + (fNSigTpcElJpsiDauPos-{cut_set[cut]['means'][ipt]})**2)"
                selection_string += f" and {cut_set[cut]['mins'][ipt]} < {nsig_sum} < {cut_set[cut]['maxs'][ipt]}"
            else:
                selection_string += f" and {cut_set[cut]['mins'][ipt]} < {cut} < {cut_set[cut]['maxs'][ipt]}"
    selection_string += ")"
    sweights = {}
    produce_sweights = cfg["outputs"]["produce_sweights"]

    ref_means = [0.03] * len(pt_mins)
    ref_sigmas = [0.03] * len(pt_mins)
    if cfg["fit_configs"]["reference_file_for_fix_sigma_mean"] is not None:
        with uproot.open(cfg["fit_configs"]["reference_file_for_fix_sigma_mean"]) as f:
            if not np.allclose(f["h_means"].axis().edges(), pt_lims):
                raise ValueError("Reference file for fixing mean and sigma has different pt bins.")
            ref_means = f["h_means"].values()
            ref_sigmas = f["h_sigmas"].values()
    elif np.array(cfg["fit_configs"]["fix_mean"]).any() or np.array(cfg["fit_configs"]["fix_mean"]).any():
        raise ValueError("Reference file for fixing mean and sigma is not provided.")

    fix_means = cfg["fit_configs"]["fix_mean"]
    fix_sigmas = cfg["fit_configs"]["fix_sigma"]
    if not isinstance(fix_means, list):
        fix_means = [fix_means] * len(pt_mins)
    if not isinstance(fix_sigmas, list):
        fix_sigmas = [fix_sigmas] * len(pt_mins)

    use_corr_bkg_ptint = cfg["fit_configs"]["pt_int"]["use_bkg_templ"]
    use_correlated_bkgs = use_corr_bkg_ptint or any(cfg["fit_configs"]["use_bkg_templ"])

    # load data
    var_to_fit = "fM"
    df = pd.DataFrame()
    for ifile, file in enumerate(cfg["inputs"]["data"]):
        df_file = pd.read_parquet(file)
        if cfg["decaytojpsi"] and "fit_delta_mass_jpsi" in cfg["fit_configs"] and cfg["fit_configs"]["fit_delta_mass_jpsi"]:
            var_to_fit = "fDeltaM"
            df_file[var_to_fit] = df_file["fM"] - df_file["fMJpsi"]
        if "data_mass_shifts" in cfg["inputs"] and cfg["inputs"]["data_mass_shifts"] is not None:
            df_file[var_to_fit] = df_file[var_to_fit] + cfg["inputs"]["data_mass_shifts"][ifile]
        # continuous index over all input files, used to match the sweights to the candidates
        df = pd.concat([df, df_file], ignore_index=True)
    df.query(selection_string, inplace=True)
    if cfg["reject_duplicates"]:
        df = remove_duplicates(df)

    # load mc and build correlated-background templates
    df_mc_sig = pd.DataFrame()
    df_mc_dk_bkg = pd.DataFrame()
    df_mc_dk_sig = pd.DataFrame()
    correlated_bkgs = []
    dfs_prd_bkg, dfs_prd_bkg_orig, fracs_ptint = [], [], []
    df_mc = pd.DataFrame()
    for file in cfg["inputs"]["mc"]:
        df_file = pd.read_parquet(file)
        if cfg["decaytojpsi"] and "fit_delta_mass_jpsi" in cfg["fit_configs"] and cfg["fit_configs"]["fit_delta_mass_jpsi"]:
            df_file[var_to_fit] = df_file["fM"] - df_file["fMJpsi"]
        df_mc = pd.concat([df_mc, df_file])
    df_mc.query(selection_string, inplace=True)
    if cfg["reject_duplicates"]:
        df_mc = remove_duplicates(df_mc)
    if particle == "B0" and cfg["decaytojpsi"]:
        df_mc_sig = df_mc.query(f"(fFlagMcMatchRec == {-flag_mc_signal} and fIsSelB0KPi < 0) or (fFlagMcMatchRec == {flag_mc_signal} and fIsSelB0KPi > 0)")
    else:
        df_mc_sig = df_mc.query(f"abs(fFlagMcMatchRec) == {flag_mc_signal}")
    df_mc_sig.query(selection_string, inplace=True)

    if use_correlated_bkgs:
        if "b_to_dk_bkg" in cfg["fit_configs"]:
            df_mc_dk = pd.DataFrame()
            for file in cfg["inputs"]["b_to_dk"]:
                df_mc_dk = pd.concat([df_mc_dk, pd.read_parquet(file)])
            df_mc_dk.query(selection_string, inplace=True)
            df_mc_dk_bkg = df_mc_dk.query(f"fFlagMcMatchRec == {flag_mc_b_to_dk}")
            df_mc_dk_sig = df_mc_dk.query(f"fFlagMcMatchRec == {-flag_mc_signal} or fFlagMcMatchRec == {flag_mc_signal}")
            if cfg["fit_configs"]["shift_bkg_templ"]:
                df_mc_dk_bkg["fM"] = df_mc_dk_bkg["fM"] + cfg["fit_configs"]["shift_bkg_templ"]
            if cfg["reject_duplicates"]:
                df_mc_dk_bkg = remove_duplicates(df_mc_dk_bkg)

        correlated_bkgs = cfg["fit_configs"]["correlated_bkgs"]
        den_norm = len(df_mc_sig) * cfg["fit_configs"]["signal_br"]["pdg"] / cfg["fit_configs"]["signal_br"]["sim"]
        for bkg in correlated_bkgs:
            if bkg['beauty_id'] is not None:
                df_prd_bkg = df_mc.query(f"fFlagMcMatchRec == {flag_mc_match_rec} and "
                                         f"abs(fPdgCodeBeautyMother) == {abs(bkg['beauty_id'])} and "
                                         f"fPdgCodeCharmMother == {bkg['charm_id']}")
            else:
                df_prd_bkg = df_mc.query(f"abs(fFlagMcMatchRec) == {bkg['flag']}")
            if cfg["fit_configs"]["shift_bkg_templ"]:
                df_prd_bkg[var_to_fit] = df_prd_bkg[var_to_fit] + cfg["fit_configs"]["shift_bkg_templ"]
            dfs_prd_bkg_orig.append(df_prd_bkg)
            fracs_ptint.append(len(df_prd_bkg) * bkg["br_pdg"] / bkg["br_sim"] / den_norm)

        # B -> DK
        if "b_to_dk_bkg" in cfg["fit_configs"]:
            den_norm = len(df_mc_dk_sig) * cfg["fit_configs"]["b_to_dk_bkg"]["signal_br"]["pdg"] / cfg["fit_configs"]["b_to_dk_bkg"]["signal_br"]["sim"]
            dfs_prd_bkg_orig.append(df_mc_dk_bkg) # We add to dfs_prd_bkg_orig so that the sampling is properly done
            fracs_ptint.append(len(df_mc_dk_bkg) * cfg["fit_configs"]["b_to_dk_bkg"]["br_pdg"] / cfg["fit_configs"]["b_to_dk_bkg"]["br_sim"] / den_norm)

        sum_fracs = sum(fracs_ptint)
        fracs_ptint_norm = [frac / sum_fracs for frac in fracs_ptint]

        dfs_prd_bkg_sampled = []
        lengths = [len(df_bkg) for df_bkg in dfs_prd_bkg_orig]
        min_positive_lenght = min(l for l in lengths if l > 0)
        sample_fracs = [
            frac * min_positive_lenght / length / max(fracs_ptint_norm)
                for frac, length in zip(fracs_ptint_norm, lengths) if length > 0
        ]
        for frac, length, df_bkg in zip(fracs_ptint_norm, lengths, dfs_prd_bkg_orig):
            if length > 0:
                sample_frac = frac * min_positive_lenght / length / max(fracs_ptint_norm) / max(sample_fracs)
                if sample_frac == 1.:
                    dfs_prd_bkg_sampled.append(df_bkg)
                else:
                    dfs_prd_bkg_sampled.append(
                        df_bkg.sample(frac=sample_frac, random_state=42))

        if cfg["fit_configs"]["pt_int"]["bkg_templ_opt"] == 1:
            dfs_prd_bkg.append(pd.concat(dfs_prd_bkg_sampled))
        else:
            dfs_prd_bkg = dfs_prd_bkg_orig

        # K(pi)-mu reflected
        frac_refl_ptint = 0.
        df_refl = None
        if "had_lep_swap_jpsi" in cfg["fit_configs"] and cfg["fit_configs"]["had_lep_swap_jpsi"]:
            df_refl = df_mc_sig.query("fIsHadronLeptonSwapped == 1")
            df_mc_sig.query("fIsHadronLeptonSwapped == 0", inplace=True)
            df_refl_inmass_range = df_refl.query(
                f"{cfg['fit_configs']['pt_int']['mass_limits'][0]} < fM < {cfg['fit_configs']['pt_int']['mass_limits'][1]}")
            frac_refl_ptint = float(len(df_refl_inmass_range))/len(df_mc_sig)

    # define output file
    outdir = cfg["outputs"]["directory"]
    outfile_name = os.path.join(outdir,
                                f"{particle}_mass{cfg['outputs']['suffix']}.root")
    file_root = uproot.recreate(outfile_name)
    file_root.close()

    # keep a copy of the configs next to the outputs for reproducibility
    with open(os.path.join(outdir, f"config_fit{cfg['outputs']['suffix']}.yml"), "w") as f:  # pylint: disable=unspecified-encoding
        yaml.dump(cfg, f, sort_keys=False)
    with open(os.path.join(outdir, f"cutset{cfg['outputs']['suffix']}.yml"), "w") as f:  # pylint: disable=unspecified-encoding
        yaml.dump(cut_set, f, sort_keys=False)

    # we first perform a pT-integrated fit
    if cfg["fit_configs"]["pt_int"]["activate"]: #pylint:disable=too-many-nested-blocks
        # we first fit MC only
        data_hdl_mc = DataHandler(df_mc_sig, var_name=var_to_fit,
                                  limits=cfg["fit_configs"]["pt_int"]["mass_limits"],
                                  nbins=cfg["plot_style"]["pt_int"]["n_bins"])
        fitter_mc_ptint = F2MassFitter(data_hdl_mc,
                                       cfg["fit_configs"]["pt_int"]["signal_funcs"],
                                       ["nobkg"],
                                       name=f"{particle}_mc_ptint",
                                       label_signal_pdf=[rf"$\mathrm{{{particle_name}}}$ signal"],
                                       extended=cfg["fit_configs"]["pt_int"]["extended"])
        if cfg["fit_configs"]["pt_int"]["signal_funcs"][0] in ["doublecb", "gaussian"]:
            fitter_mc_ptint.set_signal_initpar(0, "sigma", 0.02, limits=[0.001, 0.10])
        elif cfg["fit_configs"]["pt_int"]["signal_funcs"][0] == "doublegaus":
            fitter_mc_ptint.set_signal_initpar(0, "sigma1", 0.02, limits=[0.01, 0.10])
            fitter_mc_ptint.set_signal_initpar(0, "sigma2", 0.085, limits=[0.01, 0.25])
        fitter_mc_ptint.set_particle_mass(0, mass=pdg_mass, limits=[pdg_mass-0.05, pdg_mass+0.05])
        result = fitter_mc_ptint.mass_zfit()
        pars_doublecb = {}
        if result.converged:
            if cfg["fit_configs"]["pt_int"]["signal_funcs"][0] == "doublecb":
                for par_name in ["alphal", "alphar", "nl", "nr"]:
                    pars_doublecb[par_name] = fitter_mc_ptint.get_signal_parameter(0, par_name)[0]
            fig, axs = fitter_mc_ptint.plot_mass_fit(
                style="ATLAS",
                figsize=(8, 8),
                axis_title=rf"$M(\mathrm{{{decay_channel}}})$ (GeV/$c^2$)"
            )
            add_info_on_canvas(axs, "upper left", "MC " + cfg["plot_style"]["system"],
                               cfg["plot_style"]["energy"], pt_mins[0], pt_maxs[-1], fitter_mc_ptint)

            fig_res, axs_res = fitter_mc_ptint.plot_raw_residuals(
                style="ATLAS",
                figsize=(8, 8),
                axis_title=rf"$M(\mathrm{{{decay_channel}}})$ (GeV/$c^2$)"
            )
            add_info_on_canvas(axs_res, "upper left", "MC " + cfg["plot_style"]["system"],
                               cfg["plot_style"]["energy"], pt_mins[0], pt_maxs[-1], fitter_mc_ptint)


            fig.savefig(os.path.join(outdir, f"{particle}_mass_ptint_MC.pdf"))
            fig_res.savefig(os.path.join(outdir, f"{particle}_massres_ptint_MC.pdf"))

        # then we fit data
        data_hdl = DataHandler(df, var_name=var_to_fit,
                               limits=cfg["fit_configs"]["pt_int"]["mass_limits"],
                               nbins=cfg["plot_style"]["pt_int"]["n_bins"])
        bkg_funcs = cfg["fit_configs"]["pt_int"]["bkg_funcs"]
        label_bkg_pdf = ["Comb. bkg"]
        data_hdls_prd_bkg = []
        if use_corr_bkg_ptint:
            for i_bkg, (bkg, df_prd_bkg) in enumerate(zip(correlated_bkgs, dfs_prd_bkg)):
                data_hdls_prd_bkg.append(DataHandler(df_prd_bkg, var_name=var_to_fit,
                                                     limits=cfg["fit_configs"]["pt_int"]["mass_limits"],
                                                     nbins=cfg["plot_style"]["pt_int"]["n_bins"]))
                bkg_funcs.insert(i_bkg, "kde_grid")
                if cfg["fit_configs"]["pt_int"]["bkg_templ_opt"] == 0:
                    label_bkg_pdf.insert(i_bkg, bkg["name"])
                else:
                    label_bkg_pdf.insert(i_bkg, "Correlated backgrounds")
            if cfg["fit_configs"]["pt_int"]["bkg_templ_opt"] == 0 and "b_to_dk_bkg" in cfg["fit_configs"]["pt_int"]:
                data_hdl_dka = DataHandler(dfs_prd_bkg[-1], var_name=var_to_fit,
                            limits=cfg["fit_configs"]["pt_int"]["mass_limits"],
                            nbins=cfg["plot_style"]["pt_int"]["n_bins"])
                bkg_funcs.insert(len(dfs_prd_bkg) - 1, "kde_grid")
                label_bkg_pdf.insert(i_bkg, cfg["fit_configs"]["b_to_dk_bkg"]["name"])

        data_hdl_refl = None
        if "had_lep_swap_jpsi" in cfg["fit_configs"] and cfg["fit_configs"]["had_lep_swap_jpsi"]:
            data_hdl_refl = DataHandler(df_refl, var_name=var_to_fit,
                                        limits=cfg["fit_configs"]["pt_int"]["mass_limits"],
                                        nbins=cfg["plot_style"]["pt_int"]["n_bins"])
            bkg_funcs.insert(len(bkg_funcs)-2, "kde_grid")
            label_bkg_pdf.insert(len(bkg_funcs)-2, r"K$-\mu$ swapped")

        fitter_ptint = F2MassFitter(data_hdl,
                                    cfg["fit_configs"]["pt_int"]["signal_funcs"],
                                    bkg_funcs,
                                    name=f"{particle}_ptint",
                                    label_signal_pdf=[rf"$\mathrm{{{particle_name}}}$ signal"],
                                    label_bkg_pdf=label_bkg_pdf,
                                    extended=cfg["fit_configs"]["pt_int"]["extended"])

        if use_corr_bkg_ptint:
            for i_bkg, (bkg, data_hdl_prd_bkg) in enumerate(zip(correlated_bkgs, data_hdls_prd_bkg)):
                fitter_ptint.set_background_kde(i_bkg, data_hdl_prd_bkg)
                if i_bkg == 0:
                    if cfg["fit_configs"]["pt_int"]["fix_correlated_bkg_to_signal"]:
                        if cfg["fit_configs"]["pt_int"]["bkg_templ_opt"] == 0:
                            fitter_ptint.fix_bkg_frac_to_signal_pdf(i_bkg, 0, fracs_ptint[i_bkg])
                        else:
                            fitter_ptint.fix_bkg_frac_to_signal_pdf(i_bkg, 0, sum(fracs_ptint))
                    continue
                denom = data_hdls_prd_bkg[0].get_norm() * correlated_bkgs[0]["br_pdg"] / correlated_bkgs[0]["br_sim"]
                fitter_ptint.fix_bkg_frac_to_bkg_pdf(
                    i_bkg, 0,
                    data_hdl_prd_bkg.get_norm() * bkg["br_pdg"] / bkg["br_sim"] / denom
                )
            if cfg["fit_configs"]["pt_int"]["bkg_templ_opt"] == 0 and "b_to_dk_bkg" in cfg["fit_configs"]:
                fitter_ptint.set_background_kde(len(dfs_prd_bkg)-1, data_hdl_dka)
                denom = len(df_mc_dk_sig) * cfg["fit_configs"]["b_to_dk_bkg"]["signal_br"]["pdg"] / cfg["fit_configs"]["b_to_dk_bkg"]["signal_br"]["sim"]
                fitter_ptint.fix_bkg_frac_to_signal_pdf(
                    len(dfs_prd_bkg)-1, 0,
                    data_hdl_dka.get_norm() * cfg["fit_configs"]["b_to_dk_bkg"]["br_pdg"] / cfg["fit_configs"]["b_to_dk_bkg"]["br_sim"] / denom
                )
        if "had_lep_swap_jpsi" in cfg["fit_configs"] and cfg["fit_configs"]["had_lep_swap_jpsi"]:
            fitter_ptint.set_background_kde(len(bkg_funcs)-2, data_hdl_refl)
            fitter_ptint.fix_bkg_frac_to_signal_pdf(len(bkg_funcs)-2, 0, frac_refl_ptint)

        fitter_ptint.set_signal_initpar(0, "sigma", 0.03, limits=[0.01, 0.06])
        fitter_ptint.set_particle_mass(0, mass=pdg_mass)
        icombbkg = len(dfs_prd_bkg) if use_corr_bkg_ptint else 0
        set_comb_bkg_initpars(fitter_ptint, icombbkg, bkg_funcs[icombbkg])
        fitter_ptint.set_signal_initpar(0, "frac", 0.2, limits=[0., 1.])
        if cfg["fit_configs"]["pt_int"]["signal_funcs"][0] == "doublecb":
            for par_name in ["alphal", "alphar", "nl", "nr"]:
                fitter_ptint.set_signal_initpar(0, par_name, pars_doublecb[par_name], fix=True)
        result = fitter_ptint.mass_zfit()
        if result.converged:
            fig, axs = fitter_ptint.plot_mass_fit(
                style="ATLAS",
                figsize=(8, 8),
                axis_title=rf"$M(\mathrm{{{decay_channel}}})$ (GeV/$c^2$)",
                show_extra_info=True,
                extra_info_loc=[cfg["plot_style"]["extra_info_loc"][0], cfg["plot_style"]["extra_info_loc"][1]]
            )
            add_info_on_canvas(axs, "upper left", cfg["plot_style"]["system"], cfg["plot_style"]["energy"], pt_mins[0], pt_maxs[-1])

            fig_res, axs_res = fitter_ptint.plot_raw_residuals(
                style="ATLAS",
                figsize=(8, 8),
                axis_title=rf"$M(\mathrm{{{decay_channel}}})$ (GeV/$c^2$)"
            )
            add_info_on_canvas(axs_res, "upper left", cfg["plot_style"]["system"], cfg["plot_style"]["energy"], pt_mins[0], pt_maxs[-1])

            fig.savefig(os.path.join(outdir, f"{particle}_mass_ptint.pdf"))
            fig_res.savefig(os.path.join(outdir, f"{particle}_massres_ptint.pdf"))

            fitter_ptint.dump_to_root(
                outfile_name, option="update", suffix="_ptint")
        
            if produce_sweights:
                sweights["pt_int"] = get_sweights_df(
                    fitter_ptint, df, cfg["fit_configs"]["pt_int"]["mass_limits"])

    raw_yields, raw_yields_unc = [], []
    signif, signif_unc, s_over_b, s_over_b_unc = [], [], [], []
    means, means_unc, sigmas, sigmas_unc = [], [], [], []
    means_mc, means_mc_unc, sigmas_mc, sigmas_mc_unc = [], [], [], []

    for ipt, (pt_min, pt_max) in enumerate(zip(pt_mins, pt_maxs)): #pylint:disable=too-many-nested-blocks

        use_corr_bkg_pt = cfg["fit_configs"]["use_bkg_templ"][ipt]

        # we first fit MC only
        df_mc_sig_pt = df_mc_sig.query(f"{pt_min} < fPt < {pt_max}")
        # K(pi)-mu reflected
        df_refl_pt = None
        frac_refl_pt = 0.
        if "had_lep_swap_jpsi" in cfg["fit_configs"] and cfg["fit_configs"]["had_lep_swap_jpsi"]:
            df_refl_pt = df_refl.query(f"{pt_min} < fPt < {pt_max}")
            df_mc_sig_pt.query("fIsHadronLeptonSwapped == 0", inplace=True)
            df_refl_pt_inmass_range = df_refl_pt.query(
                f"{cfg['fit_configs']['pt_int']['mass_limits'][0]} < fM < {cfg['fit_configs']['pt_int']['mass_limits'][1]}")
            frac_refl_pt = float(len(df_refl_pt_inmass_range))/len(df_mc_sig_pt)

        data_hdl_mc = DataHandler(df_mc_sig_pt, var_name=var_to_fit,
                                  limits=cfg["fit_configs"]["mass_limits"][ipt],
                                  nbins=cfg["plot_style"]["n_bins"][ipt])
        fitter_mc_pt = F2MassFitter(data_hdl_mc,
                                    cfg["fit_configs"]["signal_funcs"][ipt],
                                    ["nobkg"],
                                    name=f"{particle}_mc_pt{pt_min:.1f}_{pt_max:.1f}",
                                    label_signal_pdf=[rf"$\mathrm{{{particle_name}}}$ signal"],
                                    extended=cfg["fit_configs"]["extended"][ipt])
        if cfg["fit_configs"]["pt_int"]["signal_funcs"][0] in ["doublecb", "gaussian"]:
            fitter_mc_pt.set_signal_initpar(0, "sigma", 0.02, limits=[0.001, 0.10])
        elif cfg["fit_configs"]["pt_int"]["signal_funcs"][0] == "doublegaus":
            fitter_mc_pt.set_signal_initpar(0, "sigma1", 0.02, limits=[0.01, 0.10])
            fitter_mc_pt.set_signal_initpar(0, "sigma2", 0.085, limits=[0.01, 0.25])
        fitter_mc_pt.set_particle_mass(0, mass=pdg_mass)
        result = fitter_mc_pt.mass_zfit()
        if result.converged:
            if cfg["fit_configs"]["signal_funcs"][ipt][0] == "doublecb":
                for par_name in ["alphal", "alphar", "nl", "nr"]:
                    pars_doublecb[par_name] = fitter_mc_ptint.get_signal_parameter(0, par_name)[0]
            fig, axs = fitter_mc_pt.plot_mass_fit(
                style="ATLAS",
                figsize=(8, 8),
                axis_title=rf"$M(\mathrm{{{decay_channel}}})$ (GeV/$c^2$)"
            )
            add_info_on_canvas(axs, "upper left", "MC " + cfg["plot_style"]["system"],
                               cfg["plot_style"]["energy"], pt_min, pt_max, fitter_mc_pt)

            fig_res, axs_res = fitter_mc_pt.plot_raw_residuals(
                style="ATLAS",
                figsize=(8, 8),
                axis_title=rf"$M(\mathrm{{{decay_channel}}})$ (GeV/$c^2$)"
            )
            add_info_on_canvas(axs_res, "upper left", "MC " + cfg["plot_style"]["system"],
                               cfg["plot_style"]["energy"], pt_min, pt_max, fitter_mc_pt)

            fig.savefig(os.path.join(outdir, f"{particle}_mass_pt{pt_min:.1f}_{pt_max:.1f}_MC.pdf"))
            fig_res.savefig(os.path.join(outdir, f"{particle}_massres_pt{pt_min:.1f}_{pt_max:.1f}_MC.pdf"))

            mean, mean_unc = fitter_mc_pt.get_signal_parameter(0, "mu")
            if cfg["fit_configs"]["signal_funcs"][ipt][0] == "doublegaus":
                sigma1, sigma1_unc = fitter_mc_pt.get_signal_parameter(0, "sigma1")
                sigma2, sigma2_unc = fitter_mc_pt.get_signal_parameter(0, "sigma2")
                if sigma1 < sigma2:
                    sigma = sigma1
                    sigma_unc = sigma1_unc
                else:
                    sigma = sigma2
                    sigma_unc = sigma2_unc
            else:
                sigma, sigma_unc = fitter_mc_pt.get_signal_parameter(0, "sigma")

            means_mc.append(mean)
            means_mc_unc.append(mean_unc)
            sigmas_mc.append(sigma)
            sigmas_mc_unc.append(sigma_unc)

        # then we fit data
        df_pt = df.query(f"{pt_min} < fPt < {pt_max}")
        data_hdl = DataHandler(df_pt, var_name=var_to_fit,
                               limits=cfg["fit_configs"]["mass_limits"][ipt],
                               nbins=cfg["plot_style"]["n_bins"][ipt])

        bkg_funcs = cfg["fit_configs"]["bkg_funcs"][ipt]
        label_bkg_pdf = ["Comb. bkg"]
        data_hdls_prd_bkg = []
        dfs_prd_bkg_pt = []
        fracs_pt = []
        if use_corr_bkg_pt:
            dfs_prd_bkg_orig_pt = [df.query(f"{pt_min} < fPt < {pt_max}") for df in dfs_prd_bkg_orig]
            den_norm = data_hdl_mc.get_norm() * cfg["fit_configs"]["signal_br"]["pdg"] / \
                cfg["fit_configs"]["signal_br"]["sim"]
            for bkg, df_prd_bkg_orig_pt in zip(correlated_bkgs, dfs_prd_bkg_orig_pt):
                fracs_pt.append(len(df_prd_bkg_orig_pt) * bkg["br_pdg"] / bkg["br_sim"] / den_norm)

            if "b_to_dk_bkg" in cfg["fit_configs"]:
                df_mc_dk_bkg_pt = df_mc_dk_bkg.query(f"{pt_min} < fPt < {pt_max}")
                df_mc_dk_sig_pt = df_mc_dk_sig.query(f"{pt_min} < fPt < {pt_max}")

                den_norm = len(df_mc_dk_sig_pt) * cfg["fit_configs"]["b_to_dk_bkg"]["signal_br"]["pdg"] / cfg["fit_configs"]["b_to_dk_bkg"]["signal_br"]["sim"]
                fracs_pt.append(len(df_mc_dk_bkg_pt) * cfg["fit_configs"]["b_to_dk_bkg"]["br_pdg"] / cfg["fit_configs"]["b_to_dk_bkg"]["br_sim"] / den_norm)

            sum_fracs = sum(fracs_pt)
            fracs_pt_norm = [frac / sum_fracs for frac in fracs_pt]

            dfs_prd_bkg_sampled_pt = []
            if cfg["fit_configs"]["bkg_templ_opt"][ipt] == 1:
                lengths = [len(df_bkg) for df_bkg in dfs_prd_bkg_orig_pt]
                min_positive_lenght = min(l for l in lengths if l > 0)
                sample_fracs = [
                    frac * min_positive_lenght / length / max(fracs_pt_norm)
                        for frac, length in zip(fracs_pt_norm, lengths) if length > 0
                ]
                for frac, length, df_bkg in zip(fracs_pt_norm, lengths, dfs_prd_bkg_orig_pt):
                    if length > 0:
                        sample_frac = frac * min_positive_lenght / length / max(fracs_pt_norm) / max(sample_fracs)
                        if sample_frac == 1.:
                            dfs_prd_bkg_sampled_pt.append(df_bkg)
                        else:
                            dfs_prd_bkg_sampled_pt.append(
                                df_bkg.sample(frac=sample_frac, random_state=42))

                dfs_prd_bkg_pt.append(pd.concat(dfs_prd_bkg_sampled_pt))
            else:
                dfs_prd_bkg_pt = dfs_prd_bkg_orig_pt

            for i_bkg, (bkg, df_prd_bkg) in enumerate(zip(correlated_bkgs, dfs_prd_bkg_pt)):
                data_hdls_prd_bkg.append(DataHandler(df_prd_bkg, var_name=var_to_fit,
                                                     limits=cfg["fit_configs"]["mass_limits"][ipt],
                                                     nbins=cfg["plot_style"]["n_bins"][ipt]))
                bkg_funcs.insert(i_bkg, "kde_grid")
                if cfg["fit_configs"]["bkg_templ_opt"][ipt] == 0:
                    label_bkg_pdf.insert(i_bkg, bkg["name"])
                else:
                    label_bkg_pdf.insert(i_bkg, "Correlated backgrounds")

            if cfg["fit_configs"]["bkg_templ_opt"][ipt] == 0 and "b_to_dk_bkg" in cfg["fit_configs"]:
                data_hdl_dka_pt = DataHandler(dfs_prd_bkg_pt[-1], var_name=var_to_fit,
                            limits=cfg["fit_configs"]["mass_limits"][ipt],
                            nbins=cfg["plot_style"]["n_bins"][ipt])
                bkg_funcs.insert(len(dfs_prd_bkg_pt) - 1, "kde_grid")
                label_bkg_pdf.insert(i_bkg, cfg["fit_configs"]["b_to_dk_bkg"]["name"])

        data_hdl_refl = None
        if "had_lep_swap_jpsi" in cfg["fit_configs"] and cfg["fit_configs"]["had_lep_swap_jpsi"]:
            data_hdl_refl = DataHandler(df_refl_pt, var_name=var_to_fit,
                                        limits=cfg["fit_configs"]["mass_limits"][ipt],
                                        nbins=cfg["plot_style"]["n_bins"][ipt])
            bkg_funcs.insert(len(bkg_funcs)-2, "kde_grid")
            label_bkg_pdf.insert(len(bkg_funcs)-2, r"K$-\mu$ swapped")

        fitter_pt = F2MassFitter(data_hdl,
                                 cfg["fit_configs"]["signal_funcs"][ipt],
                                 bkg_funcs,
                                 name=f"{particle}_pt{pt_min:.1f}_{pt_max:.1f}",
                                 label_signal_pdf=[rf"$\mathrm{{{particle_name}}}$ signal"],
                                 label_bkg_pdf=label_bkg_pdf,
                                 extended=cfg["fit_configs"]["extended"][ipt]
                                 )
        if use_corr_bkg_pt:
            for i_bkg, (bkg, data_hdl_prd_bkg) in enumerate(zip(correlated_bkgs, data_hdls_prd_bkg)):
                fitter_pt.set_background_kde(i_bkg, data_hdl_prd_bkg)
                if i_bkg == 0:
                    if cfg["fit_configs"]["fix_correlated_bkg_to_signal"][ipt]:
                        if cfg["fit_configs"]["bkg_templ_opt"][ipt] == 0:
                            fitter_pt.fix_bkg_frac_to_signal_pdf(i_bkg, 0, fracs_pt[i_bkg])
                        else:
                            fitter_pt.fix_bkg_frac_to_signal_pdf(i_bkg, 0, sum(fracs_pt))
                    continue
                denom = data_hdls_prd_bkg[0].get_norm() * correlated_bkgs[0]["br_pdg"] / correlated_bkgs[0]["br_sim"]
                fitter_pt.fix_bkg_frac_to_bkg_pdf(
                    i_bkg, 0,
                    data_hdl_prd_bkg.get_norm() * bkg["br_pdg"] / bkg["br_sim"] / denom
                )

            if cfg["fit_configs"]["bkg_templ_opt"][ipt] == 0 and "b_to_dk_bkg" in cfg["fit_configs"]:
                fitter_pt.set_background_kde(len(dfs_prd_bkg_pt) - 1, data_hdl_dka_pt)
                denom = len(df_mc_dk_sig_pt) * cfg["fit_configs"]["b_to_dk_bkg"]["signal_br"]["pdg"] / cfg["fit_configs"]["b_to_dk_bkg"]["signal_br"]["sim"]
                fitter_pt.fix_bkg_frac_to_signal_pdf(
                    len(dfs_prd_bkg_pt) - 1, 0,
                    data_hdl_dka_pt.get_norm() * cfg["fit_configs"]["b_to_dk_bkg"]["br_pdg"] / cfg["fit_configs"]["b_to_dk_bkg"]["br_sim"] / denom
                )

        if not fix_means[ipt]:
            fitter_pt.set_particle_mass(0, mass=pdg_mass, limits=[pdg_mass-0.2, pdg_mass+0.2])
        else:
            fitter_pt.set_particle_mass(0, ref_means[ipt], fix=True)  # pylint: disable=too-many-function-args
        if not fix_sigmas[ipt]:
            if pt_min == 1 and pt_max == 2:
                fitter_pt.set_signal_initpar(0, "sigma", 0.03, limits=[0.01, 0.06])
            else:
                fitter_pt.set_signal_initpar(0, "sigma", sigmas_mc[ipt], limits=[0.01, 0.1])
        else:
            fitter_pt.set_signal_initpar(0, "sigma", ref_sigmas[ipt], fix=True)
        fitter_pt.set_signal_initpar(0, "frac", 0.2, limits=[0., 1.])
        if cfg["fit_configs"]["signal_funcs"][ipt][0] == "doublecb":
            for par_name in ["alphal", "alphar", "nl", "nr"]:
                fitter_pt.set_signal_initpar(0, par_name, pars_doublecb[par_name], fix=True)
        if use_corr_bkg_pt and not cfg["fit_configs"]["fix_correlated_bkg_to_signal"][ipt]:
            fitter_pt.set_background_initpar(0, "frac", 0.05, limits=[0., 1.])
        icombbkg = len(dfs_prd_bkg_pt) if use_corr_bkg_pt else 0
        set_comb_bkg_initpars(fitter_pt, icombbkg, bkg_funcs[icombbkg])

        if "had_lep_swap_jpsi" in cfg["fit_configs"] and cfg["fit_configs"]["had_lep_swap_jpsi"]:
            fitter_pt.set_background_kde(len(bkg_funcs)-2, data_hdl_refl)
            fitter_pt.fix_bkg_frac_to_signal_pdf(len(bkg_funcs)-2, 0, frac_refl_pt)

        result = fitter_pt.mass_zfit()
        if result.converged:
            fig, axs = fitter_pt.plot_mass_fit(
                style="ATLAS",
                figsize=(8, 8),
                axis_title=rf"$M(\mathrm{{{decay_channel}}})$ (GeV/$c^2$)",
                show_extra_info=True,
                extra_info_loc=[cfg["plot_style"]["extra_info_loc"][0], cfg["plot_style"]["extra_info_loc"][1]]
            )
            add_info_on_canvas(axs, "upper left", cfg["plot_style"]["system"], cfg["plot_style"]["energy"], pt_min, pt_max)

            fig_res, axs_res = fitter_pt.plot_raw_residuals(
                style="ATLAS",
                figsize=(8, 8),
                axis_title=rf"$M(\mathrm{{{decay_channel}}})$ (GeV/$c^2$)"
            )
            add_info_on_canvas(axs_res, "upper left", cfg["plot_style"]["system"], cfg["plot_style"]["energy"], pt_min, pt_max)

            fig.savefig(os.path.join(outdir, f"{particle}_mass_pt{pt_min:.1f}_{pt_max:.1f}.pdf"))
            fig_res.savefig(os.path.join(outdir, f"{particle}_massres_pt{pt_min:.1f}_{pt_max:.1f}.pdf"))

            rawy, rawy_unc = fitter_pt.get_raw_yield(0)
            sign, sign_unc = fitter_pt.get_significance(0)
            soverb, soverb_unc = fitter_pt.get_signal_over_background(0)
            mean, mean_unc = fitter_pt.get_signal_parameter(0, "mu")
            sigma, sigma_unc = fitter_pt.get_signal_parameter(0, "sigma")

            raw_yields.append(rawy)
            raw_yields_unc.append(rawy_unc)
            signif.append(sign)
            signif_unc.append(sign_unc)
            s_over_b.append(soverb)
            s_over_b_unc.append(soverb_unc)
            means.append(mean)
            means_unc.append(mean_unc)
            sigmas.append(sigma)
            sigmas_unc.append(sigma_unc)

            fitter_pt.dump_to_root(
                outfile_name, option="update", suffix=f"_pt{pt_min:.1f}_{pt_max:.1f}")
            if produce_sweights:
                sweights[f"pt{pt_min*10:.0f}_{pt_max*10:.0f}"] = get_sweights_df(
                    fitter_pt, df_pt, cfg["fit_configs"]["mass_limits"][ipt])

    file_root = uproot.update(outfile_name)
    file_root["h_rawyields"] = create_hist(pt_lims, raw_yields, raw_yields_unc)
    file_root["h_significance"] = create_hist(pt_lims, signif, signif_unc)
    file_root["h_soverb"] = create_hist(pt_lims, s_over_b, s_over_b_unc)
    file_root["h_means"] = create_hist(pt_lims, means, means_unc)
    file_root["h_sigmas"] = create_hist(pt_lims, sigmas, sigmas_unc)
    file_root["h_means_mc"] = create_hist(pt_lims, means_mc, means_mc_unc)
    file_root["h_sigmas_mc"] = create_hist(pt_lims, sigmas_mc, sigmas_mc_unc)
    file_root.close()

    if produce_sweights:
        sweights_outfile_name = os.path.join(outdir,
                                f"{particle}_sweights{cfg['outputs']['suffix']}.parquet")
        sweights_df = pd.concat(
            [sw.assign(pt_bin=pt_bin) for pt_bin, sw in sweights.items()])
        sweights_df.to_parquet(sweights_outfile_name, index=True)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Arguments")
    parser.add_argument("--config", "-c", metavar="text", default="config_fit.yml",
                        help="yaml config file for fit", required=True)
    args = parser.parse_args()

    fit(args.config)
