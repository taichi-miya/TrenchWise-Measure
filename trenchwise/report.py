"""
report.py - reportlabを用いたPDFレポート生成モジュール
"""
from __future__ import annotations

import io
import pandas as pd
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Image, Table, TableStyle, PageBreak
from reportlab.lib.styles import getSampleStyleSheet


def _build_story_for_image(
    image_name: str,
    df: pd.DataFrame,
    orig_img_bytes: bytes,
    mask_bytes: bytes,
    overlay_bytes: bytes,
    boxplot_bytes: bytes | None,
    lineplot_bytes: bytes | None,
    scale_bar_um: float,
    styles,
) -> list:
    """1件分のレポート内容（Story要素リスト）を構築する"""
    title_style = styles["Heading1"]
    title_style.alignment = 1 # Center
    normal_style = styles["Normal"]
    normal_style.fontSize = 11

    story = []

    # 1. Header
    story.append(Paragraph(f"TrenchWise Measure Report", title_style))
    story.append(Spacer(1, 0.2 * inch))
    story.append(Paragraph(f"<b>File:</b> {image_name}", normal_style))
    story.append(Spacer(1, 0.2 * inch))

    # 2. Statistics
    valid_df = df[df["quality_flag"] == 0]
    if len(valid_df) > 0:
        n_valid = len(valid_df)
        trim_count = int(n_valid * 0.05)
        
        if trim_count > 0 and n_valid > trim_count * 2:
            stats_s = valid_df["width_um"].iloc[trim_count:-trim_count]
        else:
            stats_s = valid_df["width_um"]

        w_mean = stats_s.mean()
        w_std = stats_s.std()
        w_median = stats_s.median()
        total = len(df)
        um_per_px = df["um_per_px"].iloc[0]
        
        stat_text = (
            f"<b>Statistics:</b> (Trimmed top/bottom 5%)<br/>"
            f"- Mean Width: {w_mean:.3f} um +- {w_std:.3f} um<br/>"
            f"- Median Width: {w_median:.3f} um<br/>"
            f"- Valid Samples: {n_valid} / {total}<br/>"
            f"- Scale Bar: {scale_bar_um:.1f} um<br/>"
            f"- Resolution: {um_per_px:.6f} um/px"
        )
    else:
        stat_text = "<b>Statistics:</b> No valid measurement data."

    story.append(Paragraph(stat_text, normal_style))
    story.append(Spacer(1, 0.3 * inch))

    # 3. Images (Original, Mask, Overlay)
    max_w = 170
    max_h = 240
    
    def make_rl_img(b_bytes):
        try:
            im = Image(io.BytesIO(b_bytes))
            aspect = im.drawHeight / im.drawWidth
            if aspect > (max_h / max_w):
                # Tall image
                im.drawHeight = max_h
                im.drawWidth = max_h / aspect
            else:
                # Wide image
                im.drawWidth = max_w
                im.drawHeight = max_w * aspect
            return im
        except Exception:
            return Paragraph("Image Error", normal_style)

    img_orig = make_rl_img(orig_img_bytes)
    img_mask = make_rl_img(mask_bytes)
    img_overlay = make_rl_img(overlay_bytes)

    data = [
        ["Original", "Mask", "Overlay"],
        [img_orig, img_mask, img_overlay]
    ]
    t = Table(data, colWidths=[max_w+5]*3)
    t.setStyle(TableStyle([
        ('ALIGN', (0,0), (-1,-1), 'CENTER'),
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('BOTTOMPADDING', (0,0), (-1,0), 5),
    ]))
    story.append(t)
    story.append(Spacer(1, 0.4 * inch))

    # 4. Plots (Lineplot & Boxplot)
    plots_data = []
    
    if lineplot_bytes:
        lp_img = make_rl_img(lineplot_bytes)
        try:
            aspect = lp_img.drawHeight / lp_img.drawWidth
            lp_img.drawWidth = 350
            lp_img.drawHeight = 350 * aspect
        except Exception:
            pass
        plots_data.append([Paragraph("<b>Trench Width w(s):</b>", normal_style)])
        plots_data.append([lp_img])

    if boxplot_bytes:
        bp_img = make_rl_img(boxplot_bytes)
        try:
            aspect = bp_img.drawHeight / bp_img.drawWidth
            bp_img.drawWidth = 250
            bp_img.drawHeight = 250 * aspect
        except Exception:
            pass
        plots_data.append([Paragraph("<b>Distribution (Boxplot):</b>", normal_style)])
        plots_data.append([bp_img])
        
    if plots_data:
        t_plots = Table(plots_data, colWidths=[535])
        t_plots.setStyle(TableStyle([
            ('ALIGN', (0,0), (-1,-1), 'CENTER'),
            ('BOTTOMPADDING', (0,0), (-1,-1), 10)
        ]))
        story.append(t_plots)

    return story


def generate_pdf_report_bytes(
    image_name: str,
    df: pd.DataFrame,
    orig_img_bytes: bytes,
    mask_bytes: bytes,
    overlay_bytes: bytes,
    boxplot_bytes: bytes | None = None,
    lineplot_bytes: bytes | None = None,
    scale_bar_um: float = 5.0,
) -> bytes:
    """単一画像のPDFバイト列を返す"""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, rightMargin=30, leftMargin=30, topMargin=30, bottomMargin=30)
    styles = getSampleStyleSheet()
    
    story = _build_story_for_image(
        image_name, df, orig_img_bytes, mask_bytes, overlay_bytes, boxplot_bytes, lineplot_bytes, scale_bar_um, styles
    )
    
    doc.build(story)
    buf.seek(0)
    return buf.read()


def generate_batch_pdf_report_bytes(items: list[dict]) -> bytes:
    """
    複数画像の解析結果を1ファイルのPDF（ページ区切り）にまとめて返す。
    items: dictのリスト 
     (image_name, df, orig_img_bytes, mask_bytes, overlay_bytes, boxplot_bytes, lineplot_bytes) を持つ
    """
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, rightMargin=30, leftMargin=30, topMargin=30, bottomMargin=30)
    styles = getSampleStyleSheet()
    
    full_story = []
    for i, item in enumerate(items):
        if i > 0:
            full_story.append(PageBreak())
        
        story = _build_story_for_image(
            item["image_name"],
            item["df"],
            item["orig_img_bytes"],
            item["mask_bytes"],
            item["overlay_bytes"],
            item.get("boxplot_bytes"),
            item.get("lineplot_bytes"),
            item.get("scalebar_um", 5.0),
            styles
        )
        full_story.extend(story)

    doc.build(full_story)
    buf.seek(0)
    return buf.read()
