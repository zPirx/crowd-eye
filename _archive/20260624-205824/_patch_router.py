import pathlib

p = pathlib.Path("crowd.py")
s = p.read_text()

old = '''def route(f, model, density_weights, full_res, threshold):
    res = get_sliced_prediction(
        str(f), model, slice_height=768, slice_width=768,
        overlap_height_ratio=0.2, overlap_width_ratio=0.2,
        exclude_classes_by_id=EXCLUDE, verbose=0,
    )
    preds = res.object_prediction_list
    det_count = len(preds)

    from PIL import Image
    with Image.open(f) as im:
        wh = im.size
    try:
        score = packedness(preds, wh)
    except Exception:
        score = 0.0

    if score >= threshold:
        dens = LWCC.get_count(str(f), model_name="DM-Count",
                              model_weights=density_weights,
                              resize_img=not full_res)
        return {
            "file": f.name, "method": "density",
            "count": round(float(dens)), "det_count": det_count,
            "packedness": round(score, 2),
        }
    return {
        "file": f.name, "method": "detection",
        "count": det_count, "det_count": det_count,
        "packedness": round(score, 2),
    }'''

new = '''def route(f, model, density_weights, full_res, threshold):
    res = get_sliced_prediction(
        str(f), model, slice_height=768, slice_width=768,
        overlap_height_ratio=0.2, overlap_width_ratio=0.2,
        exclude_classes_by_id=EXCLUDE, verbose=0,
    )
    preds = res.object_prediction_list
    det_count = len(preds)

    try:
        score = packedness(preds, None)
    except Exception:
        score = 0.0

    dens = round(float(LWCC.get_count(
        str(f), model_name="DM-Count", model_weights=density_weights,
        resize_img=not full_res)))

    use_density = (score >= threshold) or (det_count < 10 and dens >= 30)

    method = "density" if use_density else "detection"
    final = dens if use_density else det_count
    return {
        "file": f.name, "method": method, "count": final,
        "det_count": det_count, "density_count": dens,
        "packedness": round(score, 2),
    }'''

if old not in s:
    raise SystemExit("ERROR: route() not found as expected - not patched")
s = s.replace(old, new, 1)

old_print = ('f"  \\u2705 {tag} {r[\'file\']}: {r[\'count\']} people "\n'
             '              f"[{r[\'method\']}, packedness={r[\'packedness\']}]")')
new_print = ('f"  \\u2705 {tag} {r[\'file\']}: {r[\'count\']} people "\n'
             '              f"[{r[\'method\']}, det={r[\'det_count\']}, "\n'
             '              f"dens={r[\'density_count\']}, packed={r[\'packedness\']}]")')
if old_print in s:
    s = s.replace(old_print, new_print, 1)
else:
    print("WARN: print line not matched, leaving output format unchanged")

p.write_text(s)
print("OK: patched crowd.py")
