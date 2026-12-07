import ROOT

def set_obj_style(hist, color, marker=ROOT.kFullCircle):
    '''
    '''
    hist.SetDirectory(0)
    hist.SetMarkerStyle(marker)
    hist.SetMarkerColor(color)
    hist.SetLineWidth(2)
    hist.SetLineColor(color)


ROOT.gStyle.SetOptStat(0)
ROOT.gStyle.SetPadLeftMargin(0.15)
ROOT.gStyle.SetPadBottomMargin(0.12)
ROOT.gStyle.SetPadTopMargin(0.05)
ROOT.gStyle.SetPadRightMargin(0.05)
ROOT.gStyle.SetPadTickX(1)
ROOT.gStyle.SetPadTickY(1)
ROOT.gStyle.SetTitleSize(0.045, "xy")
ROOT.gStyle.SetLabelSize(0.045, "xy")
ROOT.gROOT.SetBatch(True)

infiles = {
    "bp": "eff_bp_to_jpsi_k.root",
    "bz": "eff_b0_to_jpsi_kstar.root",
    "bs": "eff_bs_to_jpsi_phi.root",
}
colors = {
    "bp": ROOT.kRed+1,
    "bz": ROOT.kAzure+4,
    "bs": ROOT.kGreen+2,    
}
labels = {
    "bp": "B^{#plus}#rightarrowJ/#psiK^{#plus}#rightarrow#mu^{#plus}#mu^{#minus}K^{#plus}",
    "bz": "B^{0}#rightarrowJ/#psiK*^{0}#rightarrow#mu^{#plus}#mu^{#minus}K^{#plus}#pi^{#minus}",
    "bs": "B_{s}^{0}#rightarrowJ/#psi#phi#rightarrow#mu^{#plus}#mu^{#minus}K^{#plus}K^{#minus}"
}
hist_eff = {}
hist_eff_trig = {}
for part in ["bp", "bz", "bs"]:
    infile = ROOT.TFile.Open(infiles[part])
    hist_eff[part] = infile.Get("h_eff")
    hist_eff_trig[part] = infile.Get("h_eff_trigger")
    set_obj_style(hist_eff[part], colors[part])
    set_obj_style(hist_eff_trig[part], colors[part], ROOT.kOpenCircle)
    hist_eff[part].SetName(f"h_eff_{part}")
    hist_eff_trig[part].SetName(f"h_eff_{part}")
    hist_eff_trig[part].SetLineStyle(2)

canv = ROOT.TCanvas("canv", "", 500, 500)
leg = ROOT.TLegend(0.4, 0.2, 0.9, 0.4)
leg.SetTextSize(0.045)
leg.SetBorderSize(0)
leg.SetFillStyle(0)
for part in infiles:
    leg.AddEntry(hist_eff[part], labels[part], "lp")
lat = ROOT.TLatex()
lat.SetNDC()
lat.SetTextFont(42)
lat.SetTextSize(0.04)
lat.SetTextColor(ROOT.kBlack)
canv.DrawFrame(3, 1.e-3, 23., 1., ";#it{p}_{T} (GeV/#it{c});(Acc#times#font[152]{e})")
canv.SetLogy()
for part in infiles:
    hist_eff_trig[part].Draw("][ hist same")
    hist_eff_trig[part].Draw("pe X0 same")
    hist_eff[part].Draw("][ hist same")
    hist_eff[part].Draw("pe X0 same")
lat.DrawLatex(0.2, 0.88, "Open markers: trigger efficiency")
lat.DrawLatex(0.2, 0.82, "Full markers: full efficiency")
leg.Draw()
canv.SaveAs("efficiencies.pdf")
