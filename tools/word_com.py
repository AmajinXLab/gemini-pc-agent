"""Live Microsoft Word COM automation tools (14 tools).

Uses Windows PowerShell COM ([Runtime.InteropServices.Marshal]::GetActiveObject('Word.Application'))
via a temporary UTF-8-BOM .ps1 script (-File, avoiding Windows' 32 KB CLI limit) and UTF-8 JSON stdin.
Implements key Word COM hardening practices:
- BGR color conversion (R + G*256 + B*65536)
- Locale-independent built-in style integer constants (works on English & Indonesian Word)
- ScreenUpdating suppression + UndoRecord batching (single Ctrl+Z undo)
- Full StoryRanges + TOC field updates and Repaginate before PDF export
- Safe Save() guard (skips Save() on unsaved Document1 to avoid blocking Save As dialogs)
"""

from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import tempfile
from typing import Any, Literal

from mcp.types import ToolAnnotations

import platform_os as pos
import security

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
RO = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
RW = ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=False)

_BUILTIN_STYLE_MAP: dict[str, int] = {
    "normal": -1,
    "heading 1": -2,
    "heading 2": -3,
    "heading 3": -4,
    "heading 4": -5,
    "heading 5": -6,
    "heading 6": -7,
    "heading 7": -8,
    "heading 8": -9,
    "heading 9": -10,
    "caption": -35,
    "title": -63,
    "subtitle": -75,
    "list paragraph": -180,
}

_ALIGNMENT_MAP = {
    "left": 0,      # wdAlignParagraphLeft
    "center": 1,    # wdAlignParagraphCenter
    "right": 2,     # wdAlignParagraphRight
    "justify": 3,   # wdAlignParagraphJustify
}

_HIGHLIGHT_MAP = {
    "none": 0,
    "black": 1,
    "blue": 2,
    "turquoise": 3,
    "brightgreen": 4,
    "pink": 5,
    "red": 6,
    "yellow": 7,
    "white": 8,
    "darkblue": 9,
    "teal": 10,
    "green": 11,
    "violet": 12,
    "darkred": 13,
    "darkyellow": 14,
    "gray50": 15,
    "gray25": 16,
}

_PAPER_SIZE_MAP: dict[str, int] = {
    "letter": 2,
    "legal": 4,
    "a3": 6,
    "a4": 7,
    "f4": 41,     # Custom 21.5 x 33.0 cm (Indonesian Folio/F4)
    "folio": 41,
}

_PAGE_NUMBER_STYLE_MAP: dict[str, int] = {
    "arabic": 0,        # wdPageNumberStyleArabic
    "upper_roman": 1,   # wdPageNumberStyleUppercaseRoman
    "lower_roman": 2,   # wdPageNumberStyleLowercaseRoman
    "upper_letter": 3,  # wdPageNumberStyleUppercaseLetter
    "lower_letter": 4,  # wdPageNumberStyleLowercaseLetter
}

_HEX_COLOR_RE = re.compile(r"^#?([0-9a-fA-F]{6})$")


def _hex_to_word_bgr(color_hex: str) -> int | None:
    """Convert '#RRGGBB' (or 'RRGGBB') into Word COM BGR integer (R + G*256 + B*65536)."""
    if not color_hex:
        return None
    m = _HEX_COLOR_RE.match(color_hex.strip())
    if not m:
        return None
    hex_val = m.group(1)
    r = int(hex_val[0:2], 16)
    g = int(hex_val[2:4], 16)
    b = int(hex_val[4:6], 16)
    return (b << 16) | (g << 8) | r


_WORD_COM_PS_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = [System.Text.Encoding]::UTF8
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

function Emit-Json($obj) {
    $obj | ConvertTo-Json -Depth 6 -Compress
}

function Try-SaveDoc($doc, [bool]$shouldSave) {
    if (-not $shouldSave) {
        return @{ saved = $false; warning = "" }
    }
    if ([string]$doc.Path -ne "") {
        $doc.Save()
        return @{ saved = $true; warning = "" }
    }
    return @{ saved = $false; warning = "Document has never been saved to disk; skipped Save() to avoid a blocking Save As dialog." }
}

function Update-AllStoriesAndTocs($doc) {
    $updatedStories = 0
    foreach ($story in $doc.StoryRanges) {
        $cur = $story
        while ($null -ne $cur) {
            try { [void]$cur.Fields.Update(); $updatedStories++ } catch {}
            $cur = $cur.NextStoryRange
        }
    }
    $updatedTocs = 0
    foreach ($toc in $doc.TablesOfContents) {
        try { $toc.Update(); $updatedTocs++ } catch {}
    }
    foreach ($tof in $doc.TablesOfFigures) {
        try { $tof.Update() } catch {}
    }
    try { $doc.Repaginate() } catch {}
    return @{ stories = $updatedStories; tocs = $updatedTocs }
}

function Apply-RangeFormat($doc, $rng, $fmt) {
    $warns = New-Object System.Collections.ArrayList
    if ($null -eq $fmt) { return $warns }

    if ($null -ne $fmt.style_id) {
        try { $rng.Style = $doc.Styles.Item([int]$fmt.style_id) }
        catch { [void]$warns.Add("Built-in style id $($fmt.style_id) could not be applied.") }
    } elseif ($fmt.style -and ([string]$fmt.style).Trim() -ne "") {
        try { $rng.Style = ([string]$fmt.style).Trim() }
        catch { [void]$warns.Add("Style '$($fmt.style)' could not be applied.") }
    }
    if ($fmt.font_name -and ([string]$fmt.font_name).Trim() -ne "") {
        $rng.Font.Name = ([string]$fmt.font_name).Trim()
    }
    if ($null -ne $fmt.font_size) {
        $rng.Font.Size = [single]$fmt.font_size
    }
    if ($null -ne $fmt.bold) {
        $rng.Font.Bold = if ([bool]$fmt.bold) { -1 } else { 0 }
    }
    if ($null -ne $fmt.italic) {
        $rng.Font.Italic = if ([bool]$fmt.italic) { -1 } else { 0 }
    }
    if ($null -ne $fmt.underline) {
        $rng.Font.Underline = if ([bool]$fmt.underline) { 1 } else { 0 }
    }
    if ($null -ne $fmt.color_bgr) {
        $rng.Font.Color = [int]$fmt.color_bgr
    }
    if ($null -ne $fmt.highlight_index) {
        $rng.HighlightColorIndex = [int]$fmt.highlight_index
    }
    if ($null -ne $fmt.alignment_code) {
        $rng.ParagraphFormat.Alignment = [int]$fmt.alignment_code
    }
    if ($null -ne $fmt.line_spacing) {
        $rng.ParagraphFormat.LineSpacingRule = 5
        $rng.ParagraphFormat.LineSpacing = [single]([double]$fmt.line_spacing * 12.0)
    }
    return $warns
}

try {
    $rawIn = [Console]::In.ReadToEnd()
    $payload = $rawIn | ConvertFrom-Json
} catch {
    Emit-Json @{ ok = $false; error = "Invalid JSON payload: $($_.Exception.Message)" }
    exit 0
}

try {
    $word = [Runtime.InteropServices.Marshal]::GetActiveObject('Word.Application')
} catch {
    Emit-Json @{ ok = $false; error = 'Microsoft Word is not running or has no active COM instance.' }
    exit 0
}

if ($null -eq $word -or $word.Documents.Count -eq 0) {
    Emit-Json @{ ok = $false; error = 'Microsoft Word is running, but no document is currently open.' }
    exit 0
}

$doc = $word.ActiveDocument
$action = [string]$payload.action
$isMutating = ($action -notin @('get_active', 'inspect', 'comments_list'))
$prevScreenUpdating = $true
$undoStarted = $false

if ($isMutating) {
    try { $prevScreenUpdating = [bool]$word.ScreenUpdating; $word.ScreenUpdating = $false } catch {}
    try { $word.UndoRecord.StartCustomRecord("WindowsPCAgent:$action"); $undoStarted = $true } catch {}
}

try {
    if ($action -eq 'get_active') {
        $maxP = [int]$payload.max_paragraphs
        $maxC = [int]$payload.max_chars
        $total = [int]$doc.Paragraphs.Count
        $limit = [Math]::Min($total, $maxP)
        $items = New-Object System.Collections.ArrayList
        $chars = 0
        $truncated = ($total -gt $limit)
        for ($i = 1; $i -le $limit; $i++) {
            $txt = ([string]$doc.Paragraphs.Item($i).Range.Text) -replace "[\r\a]+$", ""
            if ($chars + $txt.Length -gt $maxC) {
                $remain = [Math]::Max(0, $maxC - $chars)
                if ($remain -gt 0) { [void]$items.Add($txt.Substring(0, $remain)) }
                $truncated = $true
                break
            }
            [void]$items.Add($txt)
            $chars += $txt.Length
        }
        Emit-Json @{
            ok = $true
            name = [string]$doc.Name
            full_name = [string]$doc.FullName
            saved = [bool]$doc.Saved
            total_paragraphs = $total
            tables_count = [int]$doc.Tables.Count
            returned_paragraphs = $items.Count
            truncated = $truncated
            paragraphs = $items
        }
    }
    elseif ($action -eq 'inspect') {
        try { $doc.Repaginate() } catch {}
        $pages = 0; $words = 0; $linesCount = 0
        try { $pages = [int]$doc.ComputeStatistics(2) } catch {}
        try { $words = [int]$doc.ComputeStatistics(0) } catch {}
        try { $linesCount = [int]$doc.ComputeStatistics(1) } catch {}

        $headings = New-Object System.Collections.ArrayList
        $pCount = [int]$doc.Paragraphs.Count
        $scanLimit = [Math]::Min($pCount, 800)
        for ($i = 1; $i -le $scanLimit; $i++) {
            $p = $doc.Paragraphs.Item($i)
            $lvl = [int]$p.OutlineLevel
            if ($lvl -ge 1 -and $lvl -le 9) {
                $htxt = ([string]$p.Range.Text) -replace "[\r\a]+$", ""
                if ($htxt.Trim() -ne "") {
                    [void]$headings.Add(@{ index = $i; level = $lvl; text = $htxt.Trim() })
                }
            }
        }
        Emit-Json @{
            ok = $true
            name = [string]$doc.Name
            full_name = [string]$doc.FullName
            saved = [bool]$doc.Saved
            pages = $pages
            words = $words
            lines = $linesCount
            paragraphs = $pCount
            sections = [int]$doc.Sections.Count
            tables = [int]$doc.Tables.Count
            inline_images = [int]$doc.InlineShapes.Count
            shapes = [int]$doc.Shapes.Count
            tocs = [int]$doc.TablesOfContents.Count
            comments = [int]$doc.Comments.Count
            track_revisions = [bool]$doc.TrackRevisions
            headings = $headings
        }
    }
    elseif ($action -eq 'append_text') {
        $text = [string]$payload.text
        $lines = [regex]::Split($text, "\r?\n")
        $added = 0
        $allWarns = New-Object System.Collections.ArrayList
        foreach ($line in $lines) {
            $rng = $doc.Content
            $rng.Collapse(0)
            if ($doc.Content.End -gt 1) {
                $rng.InsertParagraphAfter()
                $rng.Collapse(0)
            }
            $rng.Text = $line
            $w = Apply-RangeFormat $doc $rng $payload.format
            foreach ($msg in $w) { if (-not $allWarns.Contains($msg)) { [void]$allWarns.Add($msg) } }
            $added++
        }
        $saveRes = Try-SaveDoc $doc ([bool]$payload.save)
        if ($saveRes.warning) { [void]$allWarns.Add($saveRes.warning) }
        Emit-Json @{
            ok = $true
            name = [string]$doc.Name
            paragraphs_added = $added
            total_paragraphs = [int]$doc.Paragraphs.Count
            saved = [bool]$saveRes.saved
            warnings = $allWarns
        }
    }
    elseif ($action -eq 'replace_text') {
        $findText = [string]$payload.find_text
        $replaceText = [string]$payload.replace_text
        $replaceAll = [bool]$payload.replace_all
        $find = $doc.Content.Find
        $find.ClearFormatting()
        $find.Replacement.ClearFormatting()
        $replaceConst = if ($replaceAll) { 2 } else { 1 }
        $matched = [bool]$find.Execute(
            $findText, $false, $false, $false, $false, $false,
            $true, 1, $false, $replaceText, $replaceConst
        )
        $saveRes = Try-SaveDoc $doc ([bool]$payload.save -and $matched)
        Emit-Json @{
            ok = $true
            name = [string]$doc.Name
            matched = $matched
            replace_all = $replaceAll
            saved = [bool]$saveRes.saved
            save_warning = $saveRes.warning
        }
    }
    elseif ($action -eq 'format_paragraph') {
        $total = [int]$doc.Paragraphs.Count
        $startIdx = [int]$payload.start_paragraph
        $endIdx = [int]$payload.end_paragraph
        if ($startIdx -lt 0) { $startIdx = $total + 1 + $startIdx }
        if ($endIdx -lt 0) { $endIdx = $total + 1 + $endIdx }
        if ($startIdx -lt 1 -or $startIdx -gt $total -or $endIdx -lt $startIdx -or $endIdx -gt $total) {
            Emit-Json @{ ok = $false; error = "Invalid paragraph range ($startIdx..$endIdx) for document with $total paragraphs." }
            exit 0
        }
        $rng = $doc.Range($doc.Paragraphs.Item($startIdx).Range.Start, $doc.Paragraphs.Item($endIdx).Range.End)
        $warns = Apply-RangeFormat $doc $rng $payload.format
        $saveRes = Try-SaveDoc $doc ([bool]$payload.save)
        if ($saveRes.warning) { [void]$warns.Add($saveRes.warning) }
        Emit-Json @{
            ok = $true
            name = [string]$doc.Name
            start_paragraph = $startIdx
            end_paragraph = $endIdx
            formatted_count = ($endIdx - $startIdx + 1)
            saved = [bool]$saveRes.saved
            warnings = $warns
        }
    }
    elseif ($action -eq 'edit_paragraph') {
        $total = [int]$doc.Paragraphs.Count
        $idx = [int]$payload.paragraph_index
        if ($idx -lt 0) { $idx = $total + 1 + $idx }
        if ($idx -lt 1 -or $idx -gt $total) {
            Emit-Json @{ ok = $false; error = "Invalid paragraph_index ($idx) for document with $total paragraphs." }
            exit 0
        }
        $op = [string]$payload.operation
        $para = $doc.Paragraphs.Item($idx)
        $warns = New-Object System.Collections.ArrayList

        if ($op -eq 'delete') {
            $para.Range.Delete()
        } elseif ($op -eq 'replace') {
            $rng = $para.Range.Duplicate
            if ($rng.End -gt $rng.Start) { $rng.End = $rng.End - 1 }
            $rng.Text = [string]$payload.text
            $w = Apply-RangeFormat $doc $rng $payload.format
            foreach ($m in $w) { [void]$warns.Add($m) }
        } elseif ($op -eq 'insert_before') {
            $rng = $para.Range.Duplicate
            $rng.Collapse(1)
            $rng.Text = ([string]$payload.text + "`r")
            $rng.End = $rng.End - 1
            $w = Apply-RangeFormat $doc $rng $payload.format
            foreach ($m in $w) { [void]$warns.Add($m) }
        } elseif ($op -eq 'insert_after') {
            $rng = $para.Range.Duplicate
            $rng.Collapse(0)
            $rng.Text = ([string]$payload.text + "`r")
            $rng.End = $rng.End - 1
            $w = Apply-RangeFormat $doc $rng $payload.format
            foreach ($m in $w) { [void]$warns.Add($m) }
        } else {
            Emit-Json @{ ok = $false; error = "Unknown paragraph operation: $op" }
            exit 0
        }

        $saveRes = Try-SaveDoc $doc ([bool]$payload.save)
        if ($saveRes.warning) { [void]$warns.Add($saveRes.warning) }
        Emit-Json @{
            ok = $true
            name = [string]$doc.Name
            operation = $op
            paragraph_index = $idx
            total_paragraphs = [int]$doc.Paragraphs.Count
            saved = [bool]$saveRes.saved
            warnings = $warns
        }
    }
    elseif ($action -eq 'insert_table') {
        $rowsData = @($payload.rows)
        $numRows = $rowsData.Count
        if ($numRows -lt 1) { Emit-Json @{ ok = $false; error = 'rows must contain at least 1 row.' }; exit 0 }
        $numCols = 0
        foreach ($r in $rowsData) { $c = @($r).Count; if ($c -gt $numCols) { $numCols = $c } }
        if ($numCols -lt 1) { Emit-Json @{ ok = $false; error = 'rows must contain at least 1 column.' }; exit 0 }

        $rng = $doc.Content
        $rng.Collapse(0)
        if ($doc.Content.End -gt 1) { $rng.InsertParagraphAfter(); $rng.Collapse(0) }

        $tbl = $doc.Tables.Add($rng, $numRows, $numCols)
        $warns = New-Object System.Collections.ArrayList

        if ($payload.table_style -and ([string]$payload.table_style).Trim() -ne "") {
            try { $tbl.Style = ([string]$payload.table_style).Trim() }
            catch { [void]$warns.Add("Table style '$($payload.table_style)' could not be applied (may differ in non-English Word).") }
        }
        if ([bool]$payload.borders) {
            $tbl.Borders.Enable = 1
        }
        if ([bool]$payload.auto_fit) {
            try { $tbl.AutoFitBehavior(1) } catch {}
        }

        for ($r = 0; $r -lt $numRows; $r++) {
            $rowVals = @($rowsData[$r])
            try { $tbl.Rows.Item($r + 1).AllowBreakAcrossPages = 0 } catch {}
            for ($c = 0; $c -lt $numCols; $c++) {
                $val = if ($c -lt $rowVals.Count -and $null -ne $rowVals[$c]) { [string]$rowVals[$c] } else { "" }
                $cell = $tbl.Cell($r + 1, $c + 1)
                $cell.Range.Text = $val
                if ($payload.font_name -and ([string]$payload.font_name).Trim() -ne "") {
                    $cell.Range.Font.Name = ([string]$payload.font_name).Trim()
                }
                if ($null -ne $payload.font_size) {
                    $cell.Range.Font.Size = [single]$payload.font_size
                }
                if ([bool]$payload.header_row -and $r -eq 0) {
                    $cell.Range.Font.Bold = -1
                    if ($null -ne $payload.header_bg_bgr) { $cell.Shading.BackgroundPatternColor = [int]$payload.header_bg_bgr }
                    if ($null -ne $payload.header_text_bgr) { $cell.Range.Font.Color = [int]$payload.header_text_bgr }
                } elseif ([bool]$payload.zebra_striping -and ($r % 2 -eq 0) -and $r -gt 0 -and $null -ne $payload.zebra_bg_bgr) {
                    $cell.Shading.BackgroundPatternColor = [int]$payload.zebra_bg_bgr
                }
            }
        }
        if ([bool]$payload.header_row) {
            try { $tbl.Rows.Item(1).HeadingFormat = -1 } catch {}
        }

        $saveRes = Try-SaveDoc $doc ([bool]$payload.save)
        if ($saveRes.warning) { [void]$warns.Add($saveRes.warning) }
        Emit-Json @{
            ok = $true
            name = [string]$doc.Name
            rows = $numRows
            cols = $numCols
            tables_count = [int]$doc.Tables.Count
            saved = [bool]$saveRes.saved
            warnings = $warns
        }
    }
    elseif ($action -eq 'insert_list') {
        $items = @($payload.items)
        if ($items.Count -lt 1) { Emit-Json @{ ok = $false; error = 'items must contain at least 1 item.' }; exit 0 }
        $rng = $doc.Content
        $rng.Collapse(0)
        if ($doc.Content.End -gt 1) { $rng.InsertParagraphAfter(); $rng.Collapse(0) }

        $startPos = $rng.Start
        $joined = ($items | ForEach-Object { [string]$_ }) -join "`r"
        $rng.Text = $joined
        $listRng = $doc.Range($startPos, $doc.Content.End - 1)
        if ([string]$payload.list_type -eq 'number') {
            $listRng.ListFormat.ApplyNumberDefault()
        } else {
            $listRng.ListFormat.ApplyBulletDefault()
        }
        $warns = Apply-RangeFormat $doc $listRng $payload.format
        $saveRes = Try-SaveDoc $doc ([bool]$payload.save)
        if ($saveRes.warning) { [void]$warns.Add($saveRes.warning) }
        Emit-Json @{
            ok = $true
            name = [string]$doc.Name
            list_type = [string]$payload.list_type
            items_added = $items.Count
            saved = [bool]$saveRes.saved
            warnings = $warns
        }
    }
    elseif ($action -eq 'insert_image') {
        $imgPath = [string]$payload.image_path
        if (-not (Test-Path -LiteralPath $imgPath)) {
            Emit-Json @{ ok = $false; error = "Image file not found: $imgPath" }
            exit 0
        }
        $rng = $doc.Content
        $rng.Collapse(0)
        if ($doc.Content.End -gt 1) { $rng.InsertParagraphAfter(); $rng.Collapse(0) }

        $shape = $doc.InlineShapes.AddPicture($imgPath, $false, $true, $rng)
        $shape.LockAspectRatio = -1
        if ($null -ne $payload.width_cm) {
            $shape.Width = [single]$word.CentimetersToPoints([double]$payload.width_cm)
        }
        if ($payload.alt_text -and ([string]$payload.alt_text).Trim() -ne "") {
            $shape.AlternativeText = ([string]$payload.alt_text).Trim()
        }
        if ($null -ne $payload.alignment_code) {
            $shape.Range.ParagraphFormat.Alignment = [int]$payload.alignment_code
        }
        if ($payload.caption -and ([string]$payload.caption).Trim() -ne "") {
            $shape.Range.ParagraphFormat.KeepWithNext = -1
            $capRng = $doc.Content
            $capRng.Collapse(0)
            $capRng.InsertParagraphAfter()
            $capRng.Collapse(0)
            $capRng.Text = ([string]$payload.caption).Trim()
            try { $capRng.Style = $doc.Styles.Item(-35) } catch {}
            if ($null -ne $payload.alignment_code) { $capRng.ParagraphFormat.Alignment = [int]$payload.alignment_code }
        }
        $saveRes = Try-SaveDoc $doc ([bool]$payload.save)
        Emit-Json @{
            ok = $true
            name = [string]$doc.Name
            image_path = $imgPath
            width_pt = [Math]::Round([double]$shape.Width, 1)
            height_pt = [Math]::Round([double]$shape.Height, 1)
            saved = [bool]$saveRes.saved
            save_warning = $saveRes.warning
        }
    }
    elseif ($action -eq 'page_setup') {
        $secIdx = [int]$payload.section_index
        $totalSecs = [int]$doc.Sections.Count
        $targets = New-Object System.Collections.ArrayList
        if ($secIdx -eq 0) {
            for ($i = 1; $i -le $totalSecs; $i++) { [void]$targets.Add($doc.Sections.Item($i)) }
        } else {
            if ($secIdx -lt 1 -or $secIdx -gt $totalSecs) {
                Emit-Json @{ ok = $false; error = "Invalid section_index ($secIdx) for document with $totalSecs section(s)." }
                exit 0
            }
            [void]$targets.Add($doc.Sections.Item($secIdx))
        }

        foreach ($sec in $targets) {
            $ps = $sec.PageSetup
            if ($null -ne $payload.paper_size_code) {
                $ps.PaperSize = [int]$payload.paper_size_code
                if ([string]$payload.paper_size -in @('f4', 'folio')) {
                    $ps.PageWidth = [single]$word.CentimetersToPoints(21.5)
                    $ps.PageHeight = [single]$word.CentimetersToPoints(33.0)
                }
            }
            if ($null -ne $payload.orientation_code) { $ps.Orientation = [int]$payload.orientation_code }
            if ($null -ne $payload.margin_top_cm) { $ps.TopMargin = [single]$word.CentimetersToPoints([double]$payload.margin_top_cm) }
            if ($null -ne $payload.margin_bottom_cm) { $ps.BottomMargin = [single]$word.CentimetersToPoints([double]$payload.margin_bottom_cm) }
            if ($null -ne $payload.margin_left_cm) { $ps.LeftMargin = [single]$word.CentimetersToPoints([double]$payload.margin_left_cm) }
            if ($null -ne $payload.margin_right_cm) { $ps.RightMargin = [single]$word.CentimetersToPoints([double]$payload.margin_right_cm) }
        }
        $saveRes = Try-SaveDoc $doc ([bool]$payload.save)
        Emit-Json @{
            ok = $true
            name = [string]$doc.Name
            sections_updated = $targets.Count
            saved = [bool]$saveRes.saved
            save_warning = $saveRes.warning
        }
    }
    elseif ($action -eq 'set_header_footer') {
        $secIdx = [int]$payload.section_index
        $totalSecs = [int]$doc.Sections.Count
        if ($secIdx -lt 1 -or $secIdx -gt $totalSecs) {
            Emit-Json @{ ok = $false; error = "Invalid section_index ($secIdx) for document with $totalSecs section(s)." }
            exit 0
        }
        $sec = $doc.Sections.Item($secIdx)
        if ($null -ne $payload.different_first_page) {
            $sec.PageSetup.DifferentFirstPageHeaderFooter = if ([bool]$payload.different_first_page) { -1 } else { 0 }
        }
        $hfType = [int]$payload.hf_type
        $target = if ([string]$payload.target -eq 'header') { $sec.Headers.Item($hfType) } else { $sec.Footers.Item($hfType) }
        if ($null -ne $payload.link_to_previous -and $secIdx -gt 1) {
            $target.LinkToPrevious = [bool]$payload.link_to_previous
        }
        if ($null -ne $payload.text) {
            $target.Range.Text = [string]$payload.text
            if ($null -ne $payload.alignment_code) {
                $target.Range.ParagraphFormat.Alignment = [int]$payload.alignment_code
            }
        }
        if ([bool]$payload.add_page_number) {
            if ($null -ne $payload.page_number_style_code) {
                $target.PageNumbers.NumberStyle = [int]$payload.page_number_style_code
            }
            if ($null -ne $payload.restart_at) {
                $target.PageNumbers.RestartNumberingAtSection = $true
                $target.PageNumbers.StartingNumber = [int]$payload.restart_at
            }
            $pnRng = $target.Range.Duplicate
            $pnRng.Collapse(0)
            if ($target.Range.Text.Trim() -ne "") { $pnRng.InsertAfter(" ") ; $pnRng.Collapse(0) }
            [void]$doc.Fields.Add($pnRng, 33)
            if ($null -ne $payload.alignment_code) {
                $target.Range.ParagraphFormat.Alignment = [int]$payload.alignment_code
            }
        }
        $saveRes = Try-SaveDoc $doc ([bool]$payload.save)
        Emit-Json @{
            ok = $true
            name = [string]$doc.Name
            section = $secIdx
            target = [string]$payload.target
            saved = [bool]$saveRes.saved
            save_warning = $saveRes.warning
        }
    }
    elseif ($action -eq 'toc_fields') {
        $op = [string]$payload.operation
        if ($op -eq 'insert_toc') {
            $atIdx = [int]$payload.at_paragraph
            if ($atIdx -le 0) {
                $rng = $doc.Content
                $rng.Collapse(0)
                if ($doc.Content.End -gt 1) { $rng.InsertParagraphAfter(); $rng.Collapse(0) }
            } else {
                $rng = $doc.Paragraphs.Item($atIdx).Range.Duplicate
                $rng.Collapse(1)
            }
            $upper = [int]$payload.upper_level
            $lower = [int]$payload.lower_level
            $toc = $doc.TablesOfContents.Add($rng, $true, $upper, $lower)
            $toc.Update()
            $saveRes = Try-SaveDoc $doc ([bool]$payload.save)
            Emit-Json @{
                ok = $true
                name = [string]$doc.Name
                operation = 'insert_toc'
                tocs_count = [int]$doc.TablesOfContents.Count
                saved = [bool]$saveRes.saved
                save_warning = $saveRes.warning
            }
        } elseif ($op -eq 'update_all') {
            $upd = Update-AllStoriesAndTocs $doc
            $saveRes = Try-SaveDoc $doc ([bool]$payload.save)
            Emit-Json @{
                ok = $true
                name = [string]$doc.Name
                operation = 'update_all'
                stories_updated = $upd.stories
                tocs_updated = $upd.tocs
                saved = [bool]$saveRes.saved
                save_warning = $saveRes.warning
            }
        } else {
            Emit-Json @{ ok = $false; error = "Unknown toc_fields operation: $op" }
        }
    }
    elseif ($action -eq 'comments_list') {
        $list = New-Object System.Collections.ArrayList
        $cnt = [int]$doc.Comments.Count
        for ($i = 1; $i -le $cnt; $i++) {
            $cm = $doc.Comments.Item($i)
            $scopeTxt = ""
            try { $scopeTxt = ([string]$cm.Scope.Text).Trim() } catch {}
            [void]$list.Add(@{
                index = $i
                author = [string]$cm.Author
                text = ([string]$cm.Range.Text).Trim()
                scope = $scopeTxt
            })
        }
        Emit-Json @{ ok = $true; name = [string]$doc.Name; count = $cnt; comments = $list }
    }
    elseif ($action -eq 'comments_add') {
        $total = [int]$doc.Paragraphs.Count
        $idx = [int]$payload.paragraph_index
        if ($idx -lt 0) { $idx = $total + 1 + $idx }
        if ($idx -lt 1 -or $idx -gt $total) {
            Emit-Json @{ ok = $false; error = "Invalid paragraph_index ($idx) for document with $total paragraphs." }
            exit 0
        }
        $prevUser = [string]$word.UserName
        try {
            if ($payload.author -and ([string]$payload.author).Trim() -ne "") {
                $word.UserName = ([string]$payload.author).Trim()
            }
            $rng = $doc.Paragraphs.Item($idx).Range.Duplicate
            if ($rng.End -gt $rng.Start) { $rng.End = $rng.End - 1 }
            [void]$doc.Comments.Add($rng, [string]$payload.text)
        } finally {
            try { $word.UserName = $prevUser } catch {}
        }
        $saveRes = Try-SaveDoc $doc ([bool]$payload.save)
        Emit-Json @{
            ok = $true
            name = [string]$doc.Name
            paragraph_index = $idx
            comments_count = [int]$doc.Comments.Count
            saved = [bool]$saveRes.saved
            save_warning = $saveRes.warning
        }
    }
    elseif ($action -eq 'comments_delete') {
        $cnt = [int]$doc.Comments.Count
        $idx = [int]$payload.comment_index
        if ($idx -lt 1 -or $idx -gt $cnt) {
            Emit-Json @{ ok = $false; error = "Invalid comment_index ($idx) for document with $cnt comment(s)." }
            exit 0
        }
        $doc.Comments.Item($idx).Delete()
        $saveRes = Try-SaveDoc $doc ([bool]$payload.save)
        Emit-Json @{
            ok = $true
            name = [string]$doc.Name
            deleted_index = $idx
            comments_count = [int]$doc.Comments.Count
            saved = [bool]$saveRes.saved
            save_warning = $saveRes.warning
        }
    }
    elseif ($action -eq 'insert_page_break') {
        $total = [int]$doc.Paragraphs.Count
        $afterIdx = [int]$payload.after_paragraph
        if ($afterIdx -eq 0) {
            $rng = $doc.Content
            $rng.Collapse(0)
        } else {
            if ($afterIdx -lt 0) { $afterIdx = $total + 1 + $afterIdx }
            if ($afterIdx -lt 1 -or $afterIdx -gt $total) {
                Emit-Json @{ ok = $false; error = "Invalid after_paragraph ($afterIdx) for document with $total paragraphs." }
                exit 0
            }
            $rng = $doc.Paragraphs.Item($afterIdx).Range.Duplicate
            $rng.Collapse(0)
        }
        $breakType = [int]$payload.break_type
        $rng.InsertBreak($breakType)
        $saveRes = Try-SaveDoc $doc ([bool]$payload.save)
        Emit-Json @{
            ok = $true
            name = [string]$doc.Name
            after_paragraph = $afterIdx
            break_type = $breakType
            saved = [bool]$saveRes.saved
            save_warning = $saveRes.warning
        }
    }
    elseif ($action -eq 'export_pdf') {
        $outPath = [string]$payload.output_path
        $parent = Split-Path -Parent $outPath
        if ($parent -and -not (Test-Path -LiteralPath $parent)) {
            New-Item -ItemType Directory -Path $parent -Force | Out-Null
        }
        if ([bool]$payload.update_fields) {
            [void](Update-AllStoriesAndTocs $doc)
        }
        # ExportFormat=17 (PDF), OpenAfterExport=False, OptimizeFor=0 (Print), Range=0 (All),
        # From=1, To=1, Item=0 (DocumentContent, no markup), IncludeDocProps=True, KeepIRM=True,
        # CreateBookmarks=1 (Headings), DocStructureTags=True, BitmapMissingFonts=True, UseISO19005_1=False
        $doc.ExportAsFixedFormat($outPath, 17, $false, 0, 0, 1, 1, 0, $true, $true, 1, $true, $true, $false)
        Emit-Json @{
            ok = $true
            name = [string]$doc.Name
            output_path = $outPath
            exists = (Test-Path -LiteralPath $outPath)
        }
    }
    else {
        Emit-Json @{ ok = $false; error = "Unknown action: $action" }
    }
} catch {
    Emit-Json @{ ok = $false; error = "Word COM error: $($_.Exception.Message)" }
} finally {
    if ($undoStarted) { try { $word.UndoRecord.EndCustomRecord() } catch {} }
    if ($isMutating) { try { $word.ScreenUpdating = $prevScreenUpdating } catch {} }
}
"""


def _encode_ps_script(script: str) -> str:
    """Encode a PowerShell script as UTF-16LE Base64."""
    return base64.b64encode(script.encode("utf-16-le")).decode("ascii")


def _parse_json_output(raw: str) -> dict[str, Any]:
    """Parse JSON from PowerShell stdout, tolerating leading non-JSON noise lines."""
    text = (raw or "").strip()
    if not text:
        return {"ok": False, "error": "Empty response from PowerShell Word COM bridge."}
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            return data
    except ValueError:
        pass
    for line in reversed(text.splitlines()):
        candidate = line.strip()
        if candidate.startswith("{") and candidate.endswith("}"):
            try:
                data = json.loads(candidate)
                if isinstance(data, dict):
                    return data
            except ValueError:
                continue
    return {"ok": False, "error": f"Failed to parse Word COM JSON: {text[:240]}"}


def _build_format_dict(
    *,
    style: str = "",
    font_name: str = "",
    font_size: float | None = None,
    bold: bool | None = None,
    italic: bool | None = None,
    underline: bool | None = None,
    color: str = "",
    highlight: str = "",
    alignment: str = "",
    line_spacing: float | None = None,
) -> tuple[dict[str, Any] | None, str | None]:
    """Validate and convert formatting parameters into a COM-ready payload dict."""
    fmt: dict[str, Any] = {}
    if style.strip():
        low_style = style.strip().lower()
        if low_style in _BUILTIN_STYLE_MAP:
            fmt["style_id"] = _BUILTIN_STYLE_MAP[low_style]
        else:
            fmt["style"] = style.strip()
    if font_name.strip():
        fmt["font_name"] = font_name.strip()
    if font_size is not None:
        if font_size <= 0 or font_size > 200:
            return None, "ERROR: 'font_size' must be between 1 and 200 pt."
        fmt["font_size"] = float(font_size)
    if bold is not None:
        fmt["bold"] = bool(bold)
    if italic is not None:
        fmt["italic"] = bool(italic)
    if underline is not None:
        fmt["underline"] = bool(underline)
    if color.strip():
        bgr = _hex_to_word_bgr(color)
        if bgr is None:
            return None, "ERROR: 'color' must be a 6-digit hex color such as '#1E3A8A'."
        fmt["color_bgr"] = bgr
    if highlight.strip():
        key = highlight.strip().lower().replace(" ", "")
        if key not in _HIGHLIGHT_MAP:
            allowed = ", ".join(sorted(_HIGHLIGHT_MAP))
            return None, f"ERROR: Unknown highlight '{highlight}'. Allowed: {allowed}."
        fmt["highlight_index"] = _HIGHLIGHT_MAP[key]
    if alignment.strip():
        akey = alignment.strip().lower()
        if akey not in _ALIGNMENT_MAP:
            return None, "ERROR: 'alignment' must be one of: left, center, right, justify."
        fmt["alignment_code"] = _ALIGNMENT_MAP[akey]
    if line_spacing is not None:
        if line_spacing <= 0 or line_spacing > 10:
            return None, "ERROR: 'line_spacing' must be between 0.5 and 10.0."
        fmt["line_spacing"] = float(line_spacing)
    return fmt, None


def _run_word_com(payload: dict[str, Any], *, timeout: int = 35) -> dict[str, Any]:
    """Execute a Word COM action via PowerShell -File (avoids 32KB CLI limit) and return parsed JSON."""
    if not pos.IS_WINDOWS:
        return {
            "ok": False,
            "error": "Live Microsoft Word COM tools are only available on Windows desktop.",
        }
    tmp_path = ""
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".ps1",
            prefix="gpa_word_com_",
            encoding="utf-8-sig",
            delete=False,
        ) as tf:
            tf.write(_WORD_COM_PS_SCRIPT)
            tmp_path = tf.name

        proc = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                tmp_path,
            ],
            input=json.dumps(payload, ensure_ascii=False),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=CREATE_NO_WINDOW,
        )
    except FileNotFoundError as exc:
        return {"ok": False, "error": f"powershell.exe could not be executed: {exc}"}
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"Word COM operation timed out after {timeout}s."}
    except OSError as exc:
        return {"ok": False, "error": f"Failed to launch PowerShell: {exc}"}
    finally:
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass

    data = _parse_json_output(proc.stdout)
    if not data.get("ok") and not data.get("error"):
        err = (proc.stderr or "").strip() or f"PowerShell exited with code {proc.returncode}"
        return {"ok": False, "error": err}
    return data


def _format_warnings(warnings: Any) -> str:
    if isinstance(warnings, str) and warnings.strip():
        return f" | Note: {warnings.strip()}"
    if isinstance(warnings, list):
        clean = [str(w).strip() for w in warnings if str(w).strip()]
        if clean:
            return " | Note: " + "; ".join(clean)
    return ""


def register(mcp) -> None:
    @mcp.tool(annotations=RO, structured_output=False)
    def word_get_active_document(max_paragraphs: int = 50, max_chars: int = 12000) -> str:
        """Read metadata and text paragraphs from the currently open Microsoft Word document via COM.

        Args:
            max_paragraphs: Maximum paragraphs to return (1-500, default 50).
            max_chars: Maximum total characters of body text to return (200-50000, default 12000).
        """
        max_p = max(1, min(int(max_paragraphs), 500))
        max_c = max(200, min(int(max_chars), 50000))
        res = _run_word_com({"action": "get_active", "max_paragraphs": max_p, "max_chars": max_c})
        if not res.get("ok"):
            return f"ERROR: {res.get('error', 'Unknown Word COM error')}"

        paragraphs = res.get("paragraphs") or []
        if isinstance(paragraphs, str):
            paragraphs = [paragraphs]
        lines = [
            f"Document: {res.get('name', '?')}",
            f"Path: {res.get('full_name', '?')}",
            (
                f"Saved: {res.get('saved', False)} | Paragraphs: {res.get('total_paragraphs', 0)} "
                f"(showing {len(paragraphs)}) | Tables: {res.get('tables_count', 0)}"
            ),
            "",
        ]
        for idx, para in enumerate(paragraphs, start=1):
            lines.append(f"[{idx}] {para}")
        if res.get("truncated"):
            lines.append("\n...(truncated)")
        return "\n".join(lines)

    @mcp.tool(annotations=RO, structured_output=False)
    def word_inspect_document() -> str:
        """Inspect active Word document telemetry: pages, words, sections, tables, images, TOCs, comments, and heading outline."""
        res = _run_word_com({"action": "inspect"}, timeout=40)
        if not res.get("ok"):
            return f"ERROR: {res.get('error', 'Unknown Word COM error')}"

        lines = [
            f"Document: {res.get('name', '?')}",
            f"Path: {res.get('full_name', '?')}",
            (
                f"Pages: {res.get('pages', 0)} | Words: {res.get('words', 0)} | Lines: {res.get('lines', 0)} | "
                f"Paragraphs: {res.get('paragraphs', 0)} | Saved: {res.get('saved', False)}"
            ),
            (
                f"Sections: {res.get('sections', 0)} | Tables: {res.get('tables', 0)} | "
                f"Images: {res.get('inline_images', 0)} | Shapes: {res.get('shapes', 0)} | "
                f"TOCs: {res.get('tocs', 0)} | Comments: {res.get('comments', 0)} | "
                f"TrackChanges: {res.get('track_revisions', False)}"
            ),
        ]
        headings = res.get("headings") or []
        if isinstance(headings, dict):
            headings = [headings]
        if headings:
            lines.append("\nHeadings:")
            for h in headings[:60]:
                indent = "  " * max(0, int(h.get("level", 1)) - 1)
                lines.append(f"{indent}[p{h.get('index')}] H{h.get('level')}: {h.get('text')}")
        return "\n".join(lines)

    @mcp.tool(annotations=RW, structured_output=False)
    def word_append_text(
        text: str,
        style: str = "Normal",
        font_name: str = "",
        font_size: float | None = None,
        bold: bool | None = None,
        italic: bool | None = None,
        underline: bool | None = None,
        color: str = "",
        highlight: str = "",
        alignment: str = "",
        line_spacing: float | None = None,
        save: bool = False,
    ) -> str:
        """Append one or more formatted paragraphs to the end of the currently open Microsoft Word document via COM."""
        if not text:
            return "ERROR: 'text' must not be empty."
        fmt, err = _build_format_dict(
            style=style, font_name=font_name, font_size=font_size, bold=bold, italic=italic,
            underline=underline, color=color, highlight=highlight, alignment=alignment, line_spacing=line_spacing,
        )
        if err:
            return err

        res = _run_word_com({"action": "append_text", "text": text, "format": fmt, "save": bool(save)})
        if not res.get("ok"):
            return f"ERROR: {res.get('error', 'Unknown Word COM error')}"

        security.audit_log("word_append_text", f"doc={res.get('name', '')!r} added={res.get('paragraphs_added', 0)}")
        msg = (
            f"OK: appended {res.get('paragraphs_added', 0)} paragraph(s) to {res.get('name', '?')!r} "
            f"(total paragraphs: {res.get('total_paragraphs', '?')}, saved={res.get('saved', False)})"
        )
        return msg + _format_warnings(res.get("warnings"))

    @mcp.tool(annotations=RW, structured_output=False)
    def word_replace_text(
        find_text: str,
        replace_text: str,
        replace_all: bool = False,
        save: bool = False,
    ) -> str:
        """Find and replace text directly inside the currently open Microsoft Word document via COM."""
        if not find_text:
            return "ERROR: 'find_text' must not be empty."
        res = _run_word_com(
            {
                "action": "replace_text",
                "find_text": find_text,
                "replace_text": replace_text,
                "replace_all": bool(replace_all),
                "save": bool(save),
            }
        )
        if not res.get("ok"):
            return f"ERROR: {res.get('error', 'Unknown Word COM error')}"

        matched = bool(res.get("matched", False))
        security.audit_log("word_replace_text", f"doc={res.get('name', '')!r} matched={matched}")
        if not matched:
            return f"OK: no match found for {find_text!r} in {res.get('name', '?')!r}"
        msg = f"OK: replaced text in {res.get('name', '?')!r} (replace_all={replace_all}, saved={res.get('saved', False)})"
        return msg + _format_warnings(res.get("save_warning"))

    @mcp.tool(annotations=RW, structured_output=False)
    def word_format_paragraph(
        start_paragraph: int,
        end_paragraph: int | None = None,
        style: str = "",
        font_name: str = "",
        font_size: float | None = None,
        bold: bool | None = None,
        italic: bool | None = None,
        underline: bool | None = None,
        color: str = "",
        highlight: str = "",
        alignment: str = "",
        line_spacing: float | None = None,
        save: bool = False,
    ) -> str:
        """Apply typography and paragraph formatting to one or more paragraphs in the active Word document."""
        fmt, err = _build_format_dict(
            style=style, font_name=font_name, font_size=font_size, bold=bold, italic=italic,
            underline=underline, color=color, highlight=highlight, alignment=alignment, line_spacing=line_spacing,
        )
        if err:
            return err
        if not fmt:
            return "ERROR: Specify at least one formatting property."

        end_idx = start_paragraph if end_paragraph is None else end_paragraph
        res = _run_word_com(
            {
                "action": "format_paragraph",
                "start_paragraph": int(start_paragraph),
                "end_paragraph": int(end_idx),
                "format": fmt,
                "save": bool(save),
            }
        )
        if not res.get("ok"):
            return f"ERROR: {res.get('error', 'Unknown Word COM error')}"

        security.audit_log("word_format_paragraph", f"doc={res.get('name', '')!r} range={res.get('start_paragraph')}..{res.get('end_paragraph')}")
        msg = (
            f"OK: formatted paragraph(s) {res.get('start_paragraph')}..{res.get('end_paragraph')} "
            f"in {res.get('name', '?')!r} (saved={res.get('saved', False)})"
        )
        return msg + _format_warnings(res.get("warnings"))

    @mcp.tool(annotations=RW, structured_output=False)
    def word_edit_paragraph(
        paragraph_index: int,
        operation: Literal["replace", "insert_before", "insert_after", "delete"],
        text: str = "",
        style: str = "",
        font_name: str = "",
        font_size: float | None = None,
        bold: bool | None = None,
        italic: bool | None = None,
        color: str = "",
        alignment: str = "",
        save: bool = False,
    ) -> str:
        """Replace, insert before/after, or delete a specific paragraph by index in the active Word document."""
        if operation != "delete" and not text:
            return f"ERROR: 'text' is required for operation='{operation}'."
        fmt, err = _build_format_dict(
            style=style, font_name=font_name, font_size=font_size, bold=bold, italic=italic,
            color=color, alignment=alignment,
        )
        if err:
            return err

        res = _run_word_com(
            {
                "action": "edit_paragraph",
                "paragraph_index": int(paragraph_index),
                "operation": operation,
                "text": text,
                "format": fmt,
                "save": bool(save),
            }
        )
        if not res.get("ok"):
            return f"ERROR: {res.get('error', 'Unknown Word COM error')}"

        security.audit_log("word_edit_paragraph", f"doc={res.get('name', '')!r} op={operation} idx={res.get('paragraph_index')}")
        msg = (
            f"OK: {operation} at paragraph {res.get('paragraph_index')} in {res.get('name', '?')!r} "
            f"(total paragraphs: {res.get('total_paragraphs', '?')}, saved={res.get('saved', False)})"
        )
        return msg + _format_warnings(res.get("warnings"))

    @mcp.tool(annotations=RW, structured_output=False)
    def word_insert_table(
        rows: list[list[str]],
        header_row: bool = True,
        table_style: str = "Table Grid",
        header_bg_color: str = "#1E3A8A",
        header_text_color: str = "#FFFFFF",
        zebra_striping: bool = True,
        zebra_bg_color: str = "#F3F4F6",
        font_name: str = "",
        font_size: float | None = None,
        borders: bool = True,
        auto_fit: bool = True,
        save: bool = False,
    ) -> str:
        """Insert a styled table at the end of the currently open Microsoft Word document via COM."""
        if not rows or not any(rows):
            return "ERROR: 'rows' must be a non-empty 2D list of strings."

        header_bg_bgr = _hex_to_word_bgr(header_bg_color) if header_bg_color.strip() else None
        if header_bg_color.strip() and header_bg_bgr is None:
            return "ERROR: 'header_bg_color' must be a 6-digit hex color like '#1E3A8A'."
        header_text_bgr = _hex_to_word_bgr(header_text_color) if header_text_color.strip() else None
        if header_text_color.strip() and header_text_bgr is None:
            return "ERROR: 'header_text_color' must be a 6-digit hex color like '#FFFFFF'."
        zebra_bg_bgr = _hex_to_word_bgr(zebra_bg_color) if zebra_bg_color.strip() else None
        if zebra_bg_color.strip() and zebra_bg_bgr is None:
            return "ERROR: 'zebra_bg_color' must be a 6-digit hex color like '#F3F4F6'."

        res = _run_word_com(
            {
                "action": "insert_table",
                "rows": rows,
                "header_row": bool(header_row),
                "table_style": table_style,
                "header_bg_bgr": header_bg_bgr,
                "header_text_bgr": header_text_bgr,
                "zebra_striping": bool(zebra_striping),
                "zebra_bg_bgr": zebra_bg_bgr,
                "font_name": font_name,
                "font_size": font_size,
                "borders": bool(borders),
                "auto_fit": bool(auto_fit),
                "save": bool(save),
            },
            timeout=45,
        )
        if not res.get("ok"):
            return f"ERROR: {res.get('error', 'Unknown Word COM error')}"

        security.audit_log("word_insert_table", f"doc={res.get('name', '')!r} size={res.get('rows')}x{res.get('cols')}")
        msg = (
            f"OK: inserted {res.get('rows')}x{res.get('cols')} table into {res.get('name', '?')!r} "
            f"(total tables: {res.get('tables_count', '?')}, saved={res.get('saved', False)})"
        )
        return msg + _format_warnings(res.get("warnings"))

    @mcp.tool(annotations=RW, structured_output=False)
    def word_insert_list(
        items: list[str],
        list_type: Literal["bullet", "number"] = "bullet",
        font_name: str = "",
        font_size: float | None = None,
        color: str = "",
        save: bool = False,
    ) -> str:
        """Insert a bulleted or numbered list at the end of the active Microsoft Word document."""
        if not items:
            return "ERROR: 'items' must be a non-empty list of strings."
        fmt, err = _build_format_dict(font_name=font_name, font_size=font_size, color=color)
        if err:
            return err

        res = _run_word_com(
            {"action": "insert_list", "items": items, "list_type": list_type, "format": fmt, "save": bool(save)}
        )
        if not res.get("ok"):
            return f"ERROR: {res.get('error', 'Unknown Word COM error')}"

        security.audit_log("word_insert_list", f"doc={res.get('name', '')!r} type={list_type} count={res.get('items_added')}")
        msg = f"OK: inserted {res.get('items_added', 0)} {list_type} list item(s) into {res.get('name', '?')!r} (saved={res.get('saved', False)})"
        return msg + _format_warnings(res.get("warnings"))

    @mcp.tool(annotations=RW, structured_output=False)
    def word_insert_image(
        image_path: str,
        width_cm: float | None = None,
        alignment: Literal["left", "center", "right"] = "center",
        caption: str = "",
        alt_text: str = "",
        save: bool = False,
    ) -> str:
        """Insert an embedded image from disk into the active Word document with aspect-ratio lock and optional caption."""
        if not image_path or not image_path.strip():
            return "ERROR: 'image_path' must not be empty."
        ok_p, reason_p = security.check_path_access(image_path, tool_name="word_insert_image")
        if not ok_p:
            return f"ERROR: {reason_p}"

        res = _run_word_com(
            {
                "action": "insert_image",
                "image_path": image_path.strip(),
                "width_cm": float(width_cm) if width_cm is not None else None,
                "alignment_code": _ALIGNMENT_MAP.get(alignment, 1),
                "caption": caption,
                "alt_text": alt_text,
                "save": bool(save),
            }
        )
        if not res.get("ok"):
            return f"ERROR: {res.get('error', 'Unknown Word COM error')}"

        security.audit_log("word_insert_image", f"doc={res.get('name', '')!r} img={image_path!r}")
        msg = (
            f"OK: inserted image into {res.get('name', '?')!r} "
            f"({res.get('width_pt')}x{res.get('height_pt')} pt, saved={res.get('saved', False)})"
        )
        return msg + _format_warnings(res.get("save_warning"))

    @mcp.tool(annotations=RW, structured_output=False)
    def word_page_setup(
        paper_size: Literal["", "A4", "F4", "Letter", "Legal", "A3"] = "",
        orientation: Literal["", "portrait", "landscape"] = "",
        margin_top_cm: float | None = None,
        margin_bottom_cm: float | None = None,
        margin_left_cm: float | None = None,
        margin_right_cm: float | None = None,
        section_index: int = 0,
        save: bool = False,
    ) -> str:
        """Configure paper size (including Indonesian F4 21.5x33 cm), orientation, and cm margins on the active Word document.

        Args:
            paper_size: Optional paper size ('A4', 'F4', 'Letter', 'Legal', 'A3').
            orientation: Optional orientation ('portrait' or 'landscape').
            margin_top_cm: Top margin in cm (e.g. 3.0).
            margin_bottom_cm: Bottom margin in cm (e.g. 3.0).
            margin_left_cm: Left margin in cm (e.g. 4.0 for Indonesian thesis format).
            margin_right_cm: Right margin in cm (e.g. 3.0).
            section_index: 0 = apply to all sections (default), or 1-indexed section number.
            save: Save document after updating page setup.
        """
        ps_key = paper_size.strip().lower()
        ps_code = _PAPER_SIZE_MAP.get(ps_key) if ps_key else None
        ori_code = {"portrait": 0, "landscape": 1}.get(orientation.strip().lower()) if orientation.strip() else None

        res = _run_word_com(
            {
                "action": "page_setup",
                "paper_size": ps_key,
                "paper_size_code": ps_code,
                "orientation_code": ori_code,
                "margin_top_cm": margin_top_cm,
                "margin_bottom_cm": margin_bottom_cm,
                "margin_left_cm": margin_left_cm,
                "margin_right_cm": margin_right_cm,
                "section_index": int(section_index),
                "save": bool(save),
            }
        )
        if not res.get("ok"):
            return f"ERROR: {res.get('error', 'Unknown Word COM error')}"

        security.audit_log("word_page_setup", f"doc={res.get('name', '')!r} sections={res.get('sections_updated')}")
        msg = f"OK: updated page setup on {res.get('sections_updated', 0)} section(s) in {res.get('name', '?')!r} (saved={res.get('saved', False)})"
        return msg + _format_warnings(res.get("save_warning"))

    @mcp.tool(annotations=RW, structured_output=False)
    def word_set_header_footer(
        target: Literal["header", "footer"],
        text: str | None = None,
        section_index: int = 1,
        hf_variant: Literal["primary", "first_page", "even_pages"] = "primary",
        different_first_page: bool | None = None,
        link_to_previous: bool | None = None,
        alignment: Literal["", "left", "center", "right"] = "",
        add_page_number: bool = False,
        page_number_style: Literal["", "arabic", "lower_roman", "upper_roman", "lower_letter", "upper_letter"] = "",
        restart_page_number_at: int | None = None,
        save: bool = False,
    ) -> str:
        """Set header/footer text and/or Roman/Arabic page numbering for a section in the active Word document."""
        hf_map = {"primary": 1, "first_page": 2, "even_pages": 3}
        pn_code = _PAGE_NUMBER_STYLE_MAP.get(page_number_style.strip().lower()) if page_number_style.strip() else None
        align_code = _ALIGNMENT_MAP.get(alignment.strip().lower()) if alignment.strip() else None

        res = _run_word_com(
            {
                "action": "set_header_footer",
                "target": target,
                "text": text,
                "section_index": int(section_index),
                "hf_type": hf_map[hf_variant],
                "different_first_page": different_first_page,
                "link_to_previous": link_to_previous,
                "alignment_code": align_code,
                "add_page_number": bool(add_page_number),
                "page_number_style_code": pn_code,
                "restart_at": restart_page_number_at,
                "save": bool(save),
            }
        )
        if not res.get("ok"):
            return f"ERROR: {res.get('error', 'Unknown Word COM error')}"

        security.audit_log("word_set_header_footer", f"doc={res.get('name', '')!r} sec={section_index} target={target}")
        msg = f"OK: updated {target} ({hf_variant}) on section {section_index} in {res.get('name', '?')!r} (saved={res.get('saved', False)})"
        return msg + _format_warnings(res.get("save_warning"))

    @mcp.tool(annotations=RW, structured_output=False)
    def word_manage_toc_and_fields(
        operation: Literal["insert_toc", "update_all"],
        at_paragraph: int = 0,
        upper_level: int = 1,
        lower_level: int = 3,
        save: bool = False,
    ) -> str:
        """Insert an automatic Table of Contents or update all StoryRanges fields, TOCs, and pagination."""
        res = _run_word_com(
            {
                "action": "toc_fields",
                "operation": operation,
                "at_paragraph": int(at_paragraph),
                "upper_level": max(1, min(int(upper_level), 9)),
                "lower_level": max(1, min(int(lower_level), 9)),
                "save": bool(save),
            },
            timeout=45,
        )
        if not res.get("ok"):
            return f"ERROR: {res.get('error', 'Unknown Word COM error')}"

        security.audit_log("word_manage_toc_and_fields", f"doc={res.get('name', '')!r} op={operation}")
        if operation == "insert_toc":
            msg = f"OK: inserted Table of Contents in {res.get('name', '?')!r} (total TOCs: {res.get('tocs_count', 1)}, saved={res.get('saved', False)})"
        else:
            msg = (
                f"OK: updated {res.get('stories_updated', 0)} story range(s) and {res.get('tocs_updated', 0)} TOC(s) "
                f"in {res.get('name', '?')!r} (saved={res.get('saved', False)})"
            )
        return msg + _format_warnings(res.get("save_warning"))

    @mcp.tool(annotations=RW, structured_output=False)
    def word_manage_comments(
        operation: Literal["list", "add", "delete"],
        paragraph_index: int = -1,
        comment_index: int = 1,
        text: str = "",
        author: str = "WindowsPCAgent",
        save: bool = False,
    ) -> str:
        """List, add, or delete review comments in the currently open Microsoft Word document."""
        if operation == "list":
            res = _run_word_com({"action": "comments_list"})
            if not res.get("ok"):
                return f"ERROR: {res.get('error', 'Unknown Word COM error')}"
            cms = res.get("comments") or []
            if isinstance(cms, dict):
                cms = [cms]
            if not cms:
                return f"No comments in {res.get('name', '?')!r}."
            lines = [f"Comments in {res.get('name', '?')} ({len(cms)}):"]
            for c in cms:
                lines.append(f"  [{c.get('index')}] {c.get('author')}: {c.get('text')} (on: {c.get('scope', '')[:60]!r})")
            return "\n".join(lines)

        if operation == "add":
            if not text.strip():
                return "ERROR: 'text' is required when adding a comment."
            res = _run_word_com(
                {
                    "action": "comments_add",
                    "paragraph_index": int(paragraph_index),
                    "text": text,
                    "author": author,
                    "save": bool(save),
                }
            )
            if not res.get("ok"):
                return f"ERROR: {res.get('error', 'Unknown Word COM error')}"
            security.audit_log("word_manage_comments", f"doc={res.get('name', '')!r} op=add p={res.get('paragraph_index')}")
            msg = f"OK: added comment on paragraph {res.get('paragraph_index')} in {res.get('name', '?')!r} (total: {res.get('comments_count')})"
            return msg + _format_warnings(res.get("save_warning"))

        res = _run_word_com({"action": "comments_delete", "comment_index": int(comment_index), "save": bool(save)})
        if not res.get("ok"):
            return f"ERROR: {res.get('error', 'Unknown Word COM error')}"
        security.audit_log("word_manage_comments", f"doc={res.get('name', '')!r} op=delete idx={comment_index}")
        msg = f"OK: deleted comment #{comment_index} in {res.get('name', '?')!r} (remaining: {res.get('comments_count')})"
        return msg + _format_warnings(res.get("save_warning"))

    @mcp.tool(annotations=RW, structured_output=False)
    def word_insert_page_break(
        after_paragraph: int = 0,
        break_kind: Literal["page", "section_next_page", "section_continuous"] = "page",
        save: bool = False,
    ) -> str:
        """Insert a page break or section break at the end of the document or after a specific paragraph."""
        break_map = {"page": 7, "section_next_page": 2, "section_continuous": 3}
        res = _run_word_com(
            {
                "action": "insert_page_break",
                "after_paragraph": int(after_paragraph),
                "break_type": break_map[break_kind],
                "save": bool(save),
            }
        )
        if not res.get("ok"):
            return f"ERROR: {res.get('error', 'Unknown Word COM error')}"

        security.audit_log("word_insert_page_break", f"doc={res.get('name', '')!r} kind={break_kind}")
        msg = f"OK: inserted {break_kind} break in {res.get('name', '?')!r} (saved={res.get('saved', False)})"
        return msg + _format_warnings(res.get("save_warning"))

    @mcp.tool(annotations=RW, structured_output=False)
    def word_export_pdf(output_path: str, update_fields: bool = True) -> str:
        """Export the currently open Microsoft Word document directly to a navigable PDF with heading bookmarks."""
        if not output_path or not output_path.strip():
            return "ERROR: 'output_path' must not be empty."
        ok_p, reason_p = security.check_path_access(output_path, tool_name="word_export_pdf")
        if not ok_p:
            return f"ERROR: {reason_p}"

        res = _run_word_com(
            {"action": "export_pdf", "output_path": output_path.strip(), "update_fields": bool(update_fields)},
            timeout=60,
        )
        if not res.get("ok"):
            return f"ERROR: {res.get('error', 'Unknown Word COM error')}"

        security.audit_log("word_export_pdf", f"doc={res.get('name', '')!r} out={res.get('output_path', '')!r}")
        return f"OK: exported {res.get('name', '?')!r} to PDF at {res.get('output_path', output_path)}"
