"""
Script for evaluating the fs/fu, fs/fd, fs/(fu+fd), and fu/fd ratios

Run:
    python compute_cross_section.py config.yaml
"""
import argparse
import sys
sys.path.append('utils') # pylint: disable=wrong-import-position
import ROOT # pylint: disable=import-error
import yaml
from analysis_utils import get_n_events_from_zorro # pylint: disable=import-error
# pylint: disable=no-member

def set_obj_style(hist, color=ROOT.kRed+1, marker=ROOT.kFullCircle, marker_size=1, line_width=1):
    '''
    '''
    hist.SetMarkerStyle(marker)
    hist.SetMarkerSize(marker_size)
    hist.SetMarkerColor(color)
    hist.SetLineWidth(line_width)
    hist.SetLineColor(color)

def compute_ratios(config_file_name):
    '''
    Compute the cross section using the provided configuration file.

    Parameters:
    - config_file_name (str): The path to the configuration file.

    Returns:
    None
    '''

    ROOT.gStyle.SetOptStat(0)
    ROOT.gStyle.SetPadLeftMargin(0.16)
    ROOT.gStyle.SetPadBottomMargin(0.12)
    ROOT.gStyle.SetPadTopMargin(0.035)
    ROOT.gStyle.SetPadRightMargin(0.035)
    ROOT.gStyle.SetPadTickX(1)
    ROOT.gStyle.SetPadTickY(1)
    ROOT.gStyle.SetTitleSize(0.045, "xy")
    ROOT.gStyle.SetLabelSize(0.045, "xy")
    ROOT.gROOT.SetBatch(True)

    with open(config_file_name, 'r', encoding='utf-8') as yml_config_file:
        config = yaml.load(yml_config_file, yaml.FullLoader)

    hist_rawy, hist_eff, hist_corry = {}, {}, {}
    for part in ["bp", "b0", "bs"]:
        infile_rw = ROOT.TFile.Open(config["inputs"]["rawyields"][part])
        hist_rawy[part] = infile_rw.Get("h_rawyields")
        hist_rawy[part].SetDirectory(0)
        hist_rawy[part].SetName(f"h_rawyields_{part}")
        set_obj_style(hist_rawy[part])
        infile_rw.Close()
        infile_eff = ROOT.TFile.Open(config["inputs"]["efficiencies"][part])
        hist_eff[part] = infile_eff.Get("h_eff")
        hist_eff[part].SetDirectory(0)
        hist_eff[part].SetName(f"h_eff_{part}")
        set_obj_style(hist_eff[part])
        infile_eff.Close()
        hist_corry[part] = hist_rawy[part].Clone(f"hist_corry_{part}") # to be divided by lumi!
        hist_corry[part].SetDirectory(0)
        hist_corry[part].Divide(hist_eff[part])
        set_obj_style(hist_corry[part])
        n_events = get_n_events_from_zorro(
            config["lumi"]["analysis_results_files"][part], config['lumi']['zorro_folder'][part],
            config['lumi']['triggers_of_interest'][part], config['lumi']['h_collisions_path'][part]
        )
        br = config["br"][part]
        if part == "bs":
            br = br * config["br"]["phi"]
        elif part == "b0":
            br = br * config["br"]["kstar"]
        hist_corry[part].Scale(1./br/n_events/2)

    hist_fd_over_fu = hist_corry["b0"].Clone("hist_fd_over_fu")
    hist_fd_over_fu.SetDirectory(0)
    hist_fd_over_fu.Divide(hist_corry["bp"])

    hist_fs_over_fu = hist_corry["bs"].Clone("hist_fs_over_fu")
    hist_fs_over_fu.SetDirectory(0)
    hist_fs_over_fu.Divide(hist_corry["bp"])

    hist_rs = hist_fs_over_fu.Clone("hist_rs")
    hist_rs.SetDirectory(0)
    hist_rs.Scale(config["br"]["phi"] * config["br"]["bs"] / config["br"]["bp"])

    hist_fs_over_fd = hist_corry["bs"].Clone("hist_fs_over_fd")
    hist_fs_over_fd.SetDirectory(0)
    hist_fs_over_fd.Divide(hist_corry["b0"])

    hist_fu_plus_fd = hist_corry["b0"].Clone("hist_fu_plus_fd")
    hist_fu_plus_fd.Add(hist_corry["bp"])

    hist_fs_over_fd_plus_fu = hist_corry["bs"].Clone("hist_fs_over_fd_plus_fu")
    hist_fs_over_fd_plus_fu.SetDirectory(0)
    hist_fs_over_fd_plus_fu.Divide(hist_fu_plus_fd)

    pt_min = hist_fd_over_fu.GetBinLowEdge(1)
    pt_max = hist_fd_over_fu.GetXaxis().GetBinUpEdge(hist_fd_over_fu.GetNbinsX())

    canv = ROOT.TCanvas("canv", "", 1500, 1000)

    leg = ROOT.TLegend(0., 0.85, 1., 0.9)
    leg.SetTextSize(0.045)
    leg.SetBorderSize(0)
    leg.SetFillStyle(0)
    leg.SetMargin(0.1)
    leg.AddEntry(hist_rs, "ALICE B_{(s)}#rightarrowJ/#psiX, 13.6 TeV, 0.04 fb^{#minus1}", "lp")

    graph_rs_lhcb, graph_fs_over_fd_lhcb = None, None
    leg_lhcb = None
    if config["plot_lhcb"]:
        # R_s
        leg_lhcb = ROOT.TLegend(0., 0.67, 1., 0.82)
        leg_lhcb.SetTextSize(0.045)
        leg_lhcb.SetBorderSize(0)
        leg_lhcb.SetFillStyle(0)
        leg_lhcb.SetMargin(0.1)
        leg_lhcb.SetHeader("LHCb")
        pt_mins = [0.5, 2., 3., 4., 5., 6., 7., 8., 9., 10., 12., 14.]
        pt_maxs = [2., 3., 4., 5., 6., 7., 8., 9., 10., 12., 14., 40.]
        rs = [0.133, 0.132, 0.134, 0.132, 0.134, 0.129, 0.131, 0.129, 0.128, 0.128, 0.118, 0.121]
        pt_min = pt_mins[0]
        pt_max = pt_maxs[-1]
        graph_rs_lhcb = ROOT.TGraphErrors(len(pt_mins))
        graph_rs_lhcb.SetName("graph_rs_lhcb")
        for ipt, (ptmi, ptma) in enumerate(zip(pt_mins, pt_maxs)):
            pt_cent = (ptma + ptmi) / 2
            pt_unc = (ptma - ptmi) / 2
            graph_rs_lhcb.SetPoint(ipt, pt_cent, rs[ipt])
            graph_rs_lhcb.SetPointError(ipt, pt_unc, 0.002)
        set_obj_style(graph_rs_lhcb, ROOT.kAzure+2, ROOT.kOpenDiamond, 1.5, 1)
        leg_lhcb.AddEntry(graph_rs_lhcb, "B_{(s)}#rightarrowJ/#psiX, 13 TeV, 1.4 fb^{#minus1}", "lp")
        # fs_fd
        pt_cents = [2.550, 4.054, 4.913, 5.664, 6.255, 6.792, 6.926, 7.758, 8.242, 8.779, 9.262, 9.745, 10.336, 11.087, 11.839, 12.591, 13.611, 15.060, 17.691, 24.725]
        pt_unc_low = [1.040, 0.610, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0.600, 1.025, 1.670, 8.700]
        pt_unc_high = [0.620, 0.515, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0.740, 0.800, 2.470, 15.000]
        fs_fd = [0.2920, 0.2920, 0.2653, 0.2473, 0.2513, 0.2598, 0.2578, 0.2863, 0.2686, 0.2631, 0.2297, 0.2619, 0.2358, 0.2647, 0.2671, 0.2732, 0.2452, 0.2488, 0.2358, 0.2364]
        fs_fd_unc = [ 0.0155, 0.0155, 0.0135, 0.0125, 0.0135, 0.0135, 0.0135, 0.0155, 0.0135, 0.0135, 0.0125, 0.0135, 0.0125, 0.0135, 0.0135, 0.0145, 0.0125, 0.0125, 0.0115, 0.0140]
        graph_fs_over_fd_lhcb = ROOT.TGraphAsymmErrors(len(pt_cents))
        graph_fs_over_fd_lhcb.SetName("graph_rs_lhcb")
        for ipt, pt_cent in enumerate(pt_cents):
            graph_fs_over_fd_lhcb.SetPoint(ipt, pt_cent, fs_fd[ipt])
            graph_fs_over_fd_lhcb.SetPointError(ipt, pt_unc_low[ipt], pt_unc_high[ipt], fs_fd_unc[ipt], fs_fd_unc[ipt])
        set_obj_style(graph_fs_over_fd_lhcb, ROOT.kAzure+4, ROOT.kOpenSquare, 1., 1)
        leg_lhcb.AddEntry(graph_fs_over_fd_lhcb, "B_{(s)}#rightarrowD_{(s)}#pi, 7 TeV, 1.0 fb^{#minus1}", "lp")

    graph_fd_over_fu_cms, graph_rs_cms, graph_rs_cms_tag, graph_rs_cms_probe, \
        graph_fd_over_fu_cms_tag, graph_fd_over_fu_cms_probe, graph_fd_over_fu_cms_oc, \
            graph_fs_over_fd_cms_tag, graph_fs_over_fd_cms_oc, \
                graph_fs_over_fu_cms_tag, graph_fs_over_fu_cms_oc, graph_fs_over_fu_cms = (None for _ in range(12))
    leg_cms = None
    if config["plot_cms"]:
        leg_cms = ROOT.TLegend(0., 0.39, 1., 0.64)
        leg_cms.SetTextSize(0.045)
        leg_cms.SetBorderSize(0)
        leg_cms.SetFillStyle(0)
        leg_cms.SetMargin(0.1)
        leg_cms.SetHeader("CMS")
        infile_cms = ROOT.TFile.Open("/home/fgrosa/analysis_b2jpsi/b_analysis/ff_ratios/HEPData-ins2610522-v3-root.root")
        graph_fd_over_fu_cms = infile_cms.Get("Figure 3a/Graph1D_y1")
        graph_fd_over_fu_cms.SetName("graph_fd_over_fu_cms")
        set_obj_style(graph_fd_over_fu_cms, ROOT.kGreen+3, ROOT.kFullCircle, 1., 1)
        graph_rs_cms = infile_cms.Get("Figure 2a/Graph1D_y1")
        graph_rs_cms.SetName("graph_rs_cms")
        set_obj_style(graph_rs_cms, ROOT.kGreen+3, ROOT.kFullCircle, 1., 1)
        pt_max = 70.
        leg_cms.AddEntry(graph_fd_over_fu_cms, "B_{(s)}#rightarrowJ/#psiX, 13 TeV, 61.1 fb^{#minus1}", "lp")

        infile_cms_oc = ROOT.TFile.Open("/home/fgrosa/analysis_b2jpsi/b_analysis/ff_ratios/HEPData-ins3118755-v1-root.root")
        graph_rs_cms_tag = infile_cms_oc.Get("Figure 6a tag/Graph1D_y1")
        graph_rs_cms_probe = infile_cms_oc.Get("Figure 6a probe/Graph1D_y1")
        graph_fd_over_fu_cms_tag = infile_cms_oc.Get("Figure 7a tag/Graph1D_y1")
        graph_fd_over_fu_cms_probe = infile_cms_oc.Get("Figure 7a probe/Graph1D_y1")
        graph_fd_over_fu_cms_oc = infile_cms_oc.Get("Figure 7a open-charm/Graph1D_y1")
        graph_fs_over_fd_cms_tag = infile_cms_oc.Get("Figure 9a tag/Graph1D_y1")
        graph_fs_over_fd_cms_oc = infile_cms_oc.Get("Figure 9a open-charm/Graph1D_y1")
        graph_fs_over_fu_cms_tag = infile_cms_oc.Get("Figure 9b tag/Graph1D_y1")
        graph_fs_over_fu_cms_oc = infile_cms_oc.Get("Figure 9b open-charm/Graph1D_y1")
        graph_fs_over_fu_cms = infile_cms_oc.Get("Figure 9b PRL 131 2023 121901/Graph1D_y1")
        set_obj_style(graph_rs_cms_tag, ROOT.kGreen+2, ROOT.kFullSquare, 1., 1)
        set_obj_style(graph_fd_over_fu_cms_tag, ROOT.kGreen+2, ROOT.kFullSquare, 1., 1)
        set_obj_style(graph_fs_over_fd_cms_tag, ROOT.kGreen+2, ROOT.kFullSquare, 1., 1)
        set_obj_style(graph_fs_over_fu_cms_tag, ROOT.kGreen+2, ROOT.kFullSquare, 1., 1)
        set_obj_style(graph_rs_cms_probe, ROOT.kSpring-6, ROOT.kFullDiamond, 1.5, 1)
        set_obj_style(graph_fd_over_fu_cms_probe, ROOT.kSpring-6, ROOT.kFullDiamond, 1.5, 1)
        set_obj_style(graph_fs_over_fu_cms_oc, ROOT.kGreen+3, ROOT.kOpenCircle, 1., 1)
        set_obj_style(graph_fs_over_fd_cms_oc, ROOT.kGreen+3, ROOT.kOpenCircle, 1., 1)
        set_obj_style(graph_fd_over_fu_cms_oc, ROOT.kGreen+3, ROOT.kOpenCircle, 1., 1)
        set_obj_style(graph_fs_over_fu_cms, ROOT.kGreen+3, ROOT.kFullCircle, 1., 1)
        leg_cms.AddEntry(graph_fd_over_fu_cms_tag, "B_{(s)}#rightarrowJ/#psiX (tag), 13 TeV, 41.6 fb^{#minus1}", "lp")
        leg_cms.AddEntry(graph_fd_over_fu_cms_probe, "B_{(s)}#rightarrowJ/#psiX (probe), 13 TeV, 41.6 fb^{#minus1}", "lp")
        leg_cms.AddEntry(graph_fd_over_fu_cms_oc, "B_{(s)}#rightarrowD_{(s)}#pi, 13 TeV, 41.6 fb^{#minus1}", "lp")

    graph_fs_over_fd_atlas = None
    leg_atlas = None
    if config["plot_atlas"]:
        leg_atlas = ROOT.TLegend(0., 0.31, 1., 0.36)
        leg_atlas.SetTextSize(0.045)
        leg_atlas.SetBorderSize(0)
        leg_atlas.SetFillStyle(0)
        leg_atlas.SetMargin(0.1)
        pt_cents = [13.05, 15.84, 18.23, 21.03, 25.2, 34.0]
        pt_unc_low = [5.0, 1.5, 1.5, 1.5, 2.1, 5.0]
        pt_unc_high = [1.5, 1.5, 1.5, 1.5, 3.8, 16.0]
        fs_fd = [0.2236, 0.2350, 0.2361, 0.2550, 0.2275, 0.2625]
        fs_fd_unc = [0.016, 0.016, 0.017, 0.016, 0.016, 0.019]
        graph_fs_over_fd_atlas = ROOT.TGraphAsymmErrors(len(pt_cents))
        graph_fs_over_fd_atlas.SetName("graph_fs_over_fd_atlas")
        for ipt, pt_cent in enumerate(pt_cents):
            graph_fs_over_fd_atlas.SetPoint(ipt, pt_cent, fs_fd[ipt])
            graph_fs_over_fd_atlas.SetPointError(ipt, pt_unc_low[ipt], pt_unc_high[ipt], fs_fd_unc[ipt], fs_fd_unc[ipt])
        set_obj_style(graph_fs_over_fd_atlas, ROOT.kBlack, ROOT.kFullCircle, 1., 1)
        leg_atlas.AddEntry(graph_fs_over_fd_atlas, "ATLAS B_{(s)}#rightarrowJ/#psiX (probe), 7 TeV, 2.47 fb^{#minus1}", "lp")

    pt_min = 0.5
    pt_max = 70.
    line_at_one = ROOT.TLine(pt_min, 1., pt_max, 1.)
    line_at_one.SetLineStyle(2)
    line_at_one.SetLineWidth(1)
    line_at_one.SetLineColor(ROOT.kGray+2)

    canv.Divide(3, 2)
    frame = canv.cd(1).DrawFrame(pt_min, 0., pt_max, 2., ";#it{p}_{T} (GeV/#it{c});#it{f}_{d}/#it{f_{u}}")
    frame.GetYaxis().SetDecimals()
    line_at_one.Draw()
    if graph_fd_over_fu_cms is not None:
        graph_fd_over_fu_cms.Draw("pz")
        graph_fd_over_fu_cms_tag.Draw("pz")
        graph_fd_over_fu_cms_probe.Draw("pz")
        graph_fd_over_fu_cms_oc.Draw("pz")
    hist_fd_over_fu.Draw("same")
    frame = canv.cd(2).DrawFrame(pt_min, 0., pt_max, 0.5, ";#it{p}_{T} (GeV/#it{c});#it{f}_{s}/#it{f_{u}}")
    frame.GetYaxis().SetDecimals()
    if graph_fs_over_fu_cms_tag is not None:
        graph_fs_over_fu_cms_tag.Draw("pz")
        graph_fs_over_fu_cms_oc.Draw("pz")
        graph_fs_over_fu_cms.Draw("pz")
    hist_fs_over_fu.Draw("same")
    frame = canv.cd(3).DrawFrame(pt_min, 0., pt_max, 0.5, ";#it{p}_{T} (GeV/#it{c});#it{f}_{s}/#it{f_{d}}")
    frame.GetYaxis().SetDecimals()
    if graph_fs_over_fd_lhcb is not None:
        graph_fs_over_fd_lhcb.Draw("pz")
    if graph_fs_over_fd_atlas is not None:
        graph_fs_over_fd_atlas.Draw("pz")
    if graph_fs_over_fd_cms_tag is not None:
        graph_fs_over_fd_cms_tag.Draw("pz")
        graph_fs_over_fd_cms_oc.Draw("pz")
    hist_fs_over_fd.Draw("same")
    frame = canv.cd(4).DrawFrame(pt_min, 0., pt_max, 0.25, ";#it{p}_{T} (GeV/#it{c});#it{f}_{s}/(#it{f_{u}}+#it{f_{d}})")
    hist_fs_over_fd_plus_fu.Draw("same")
    frame = canv.cd(5).DrawFrame(pt_min, 0., pt_max, 0.25,
                                 ";#it{p}_{T} (GeV/#it{c});#it{R}_{s} = #it{f_{s}}/#it{f_{u}}#times (BR(#phi) BR(B_{s}^{0}) / BR(B^{+}))")
    frame.GetYaxis().SetDecimals()
    if graph_rs_lhcb is not None:
        graph_rs_lhcb.Draw("pz")
    if graph_rs_cms is not None:
        graph_rs_cms.Draw("pz")
        graph_rs_cms_tag.Draw("pz")
        graph_rs_cms_probe.Draw("pz")
    hist_rs.Draw("same")
    canv.cd(6)
    leg.Draw()
    if config['plot_lhcb']:
        leg_lhcb.Draw()
    if config['plot_cms']:
        leg_cms.Draw()
    if config['plot_atlas']:
        leg_atlas.Draw()
    canv.SaveAs(f"{config['output_file'].replace('.root', '.pdf')}")

    output_file = ROOT.TFile(config["output_file"], "recreate")
    canv.Draw()
    hist_fd_over_fu.Write()
    hist_fs_over_fu.Write()
    hist_fs_over_fd.Write()
    hist_fd_over_fu.Fit("pol0")
    hist_rs.Write()
    hist_fs_over_fd_plus_fu.Write()
    for part in ["bp", "b0", "bs"]:
        hist_rawy[part].Write()
        hist_eff[part].Write()
        hist_corry[part].Write()
    if graph_rs_lhcb is not None:
        graph_rs_lhcb.Write()
        graph_fs_over_fd_lhcb.Write()
    if graph_fd_over_fu_cms is not None:
        graph_fd_over_fu_cms.Write()
        graph_fs_over_fd_cms_tag.Write()
        graph_fs_over_fd_cms_oc.Write()
        graph_rs_cms.Write()
        graph_rs_cms_tag.Write()
        graph_rs_cms_probe.Write()
        graph_fd_over_fu_cms_tag.Write()
        graph_fd_over_fu_cms_probe.Write()
        graph_fd_over_fu_cms_oc.Write()
    if graph_fs_over_fd_atlas is not None:
        graph_fs_over_fd_atlas.Write()
    output_file.Close()

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Arguments')
    parser.add_argument('configFileName', metavar='text', default='config.yaml')
    args = parser.parse_args()
    compute_ratios(args.configFileName)

