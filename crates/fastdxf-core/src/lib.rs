//! ASCII DXF readers for compiled tags and direct modelspace LINE coordinates.
pub mod compiled;
mod tags;
#[cfg(test)]
mod tests;

use tags::{fields, number, records, Tags};

/// The caller should use ezdxf for other formats or unusual record structures.
#[derive(Debug)]
pub struct UseEzdxf;

#[derive(Default)]
struct Sections<'a> {
    header: Option<&'a [u8]>,
    tables: Option<&'a [u8]>,
    blocks: Option<&'a [u8]>,
    entities: Option<&'a [u8]>,
    has_subclass_markers: bool,
}

impl<'a> Sections<'a> {
    fn scan(bytes: &'a [u8]) -> Result<Self, UseEzdxf> {
        let mut result = Self::default();
        let mut tags = Tags::new(bytes);
        let mut active = None;
        let mut is_dimstyle = false;
        while let Some(tag) = tags.next()? {
            if tag.code != 0 {
                if tag.code == 100 {
                    result.has_subclass_markers = true;
                }
                // A DIMSTYLE handle is 105. Its R12 group 5 is an optional arrow block name.
                if (tag.code == 105 || (tag.code == 5 && !is_dimstyle))
                    && tag.value.trim_ascii().is_empty()
                {
                    return Err(UseEzdxf);
                }
                continue;
            }
            let kind = tag.value.trim_ascii();
            is_dimstyle = kind == b"DIMSTYLE";
            match kind {
                b"SECTION" if active.is_none() => {
                    let name = tags.next()?.ok_or(UseEzdxf)?;
                    if name.code != 2 {
                        return Err(UseEzdxf);
                    }
                    active = Some((name.value, tags.pos));
                }
                b"ENDSEC" => {
                    let (name, start) = active.take().ok_or(UseEzdxf)?;
                    let slot = match name {
                        b"HEADER" => &mut result.header,
                        b"TABLES" => &mut result.tables,
                        b"BLOCKS" => &mut result.blocks,
                        b"ENTITIES" => &mut result.entities,
                        _ => continue,
                    };
                    if slot.replace(&bytes[start..tag.start]).is_some() {
                        return Err(UseEzdxf);
                    }
                }
                b"EOF" if active.is_none() => return Ok(result),
                b"SECTION" | b"EOF" => return Err(UseEzdxf),
                _ if active.is_none() => return Err(UseEzdxf),
                _ => {}
            }
        }
        Err(UseEzdxf)
    }

    fn version(&self) -> Result<&[u8], UseEzdxf> {
        let mut tags = Tags::new(self.header.unwrap_or_default());
        while let Some(tag) = tags.next()? {
            if tag.code == 9 && tag.value == b"$ACADVER" {
                let version = tags.next()?.ok_or(UseEzdxf)?;
                if version.code == 1 {
                    return Ok(version.value);
                }
                return Err(UseEzdxf);
            }
        }
        Ok(b"AC1009")
    }
}

#[derive(Default)]
struct Layouts<'a> {
    model: Option<&'a [u8]>,
    paper: Option<&'a [u8]>,
}

fn name_and_handle(body: &[u8]) -> Result<(&[u8], Option<&[u8]>), UseEzdxf> {
    let mut name = None;
    let mut handle = None;
    fields(body, |tag| {
        match tag.code {
            2 => name = Some(tag.value),
            5 => handle = Some(tag.value),
            _ => {}
        }
        Ok(())
    })?;
    Ok((name.ok_or(UseEzdxf)?, handle))
}

impl<'a> Layouts<'a> {
    fn from_tables(tables: &'a [u8]) -> Result<Self, UseEzdxf> {
        let mut layouts = Self::default();
        let mut table = None;
        records(tables, |kind, body| {
            match kind {
                b"TABLE" if table.is_none() => table = Some(name_and_handle(body)?.0),
                b"ENDTAB" if table.is_some() => table = None,
                _ if table != Some(kind) => return Err(UseEzdxf),
                b"BLOCK_RECORD" => {
                    let (name, handle) = name_and_handle(body)?;
                    let slot = if name.eq_ignore_ascii_case(b"*Model_Space") {
                        &mut layouts.model
                    } else if name.eq_ignore_ascii_case(b"*Paper_Space") {
                        &mut layouts.paper
                    } else {
                        return Ok(());
                    };
                    if slot.replace(handle.ok_or(UseEzdxf)?).is_some() {
                        return Err(UseEzdxf);
                    }
                }
                _ => {}
            }
            Ok(())
        })?;
        if table.is_some() {
            return Err(UseEzdxf);
        }
        Ok(layouts)
    }

    fn is_model(&self, line: &Line) -> Result<bool, UseEzdxf> {
        if let Some(owner) = line.owner {
            if Some(owner) == self.model {
                return Ok(true);
            }
            if Some(owner) == self.paper {
                return Ok(false);
            }
            // ezdxf synthesizes missing layout records and assigns handles.
            if self.model.is_none() || self.paper.is_none() {
                return Err(UseEzdxf);
            }
        }
        Ok(!line.paperspace)
    }
}

#[derive(Default)]
struct Line<'a> {
    points: [f64; 6],
    owner: Option<&'a [u8]>,
    paperspace: bool,
}

impl<'a> Line<'a> {
    fn parse(body: &'a [u8]) -> Result<Self, UseEzdxf> {
        let mut line = Self::default();
        let mut last = 0;
        let mut base_class = true;
        fields(body, |tag| {
            let code = tag.code;
            if matches!(last, 10 | 11) && code != last + 10 {
                return Err(UseEzdxf);
            }
            match code {
                10 | 11 => {
                    let i = if code == 10 { 0 } else { 3 };
                    line.points[i] = number(tag.value)?;
                    line.points[i + 2] = 0.0;
                }
                20 | 21 | 30 | 31 => {
                    if last != code - 10 {
                        return Err(UseEzdxf);
                    }
                    let i = if code % 10 == 0 { 0 } else { 3 };
                    line.points[i + (code / 10 - 1) as usize] = number(tag.value)?;
                }
                67 => line.paperspace = number::<i32>(tag.value)? != 0,
                100 => base_class = false,
                330 if base_class && line.owner.is_some() => return Err(UseEzdxf),
                330 if base_class => line.owner = Some(tag.value),
                _ => {}
            }
            last = code;
            Ok(())
        })?;
        if matches!(last, 10 | 11) {
            return Err(UseEzdxf);
        }
        Ok(line)
    }
}

fn model_block_lines(blocks: &[u8], r12: bool, out: &mut Vec<f64>) -> Result<(), UseEzdxf> {
    let mut in_model = None;
    records(blocks, |kind, body| {
        match kind {
            b"BLOCK" if in_model.is_none() => {
                let (name, _) = name_and_handle(body)?;
                let legacy_model = name.eq_ignore_ascii_case(b"$Model_Space");
                if legacy_model && !r12 {
                    // Its meaning depends on the block's subclass markers.
                    return Err(UseEzdxf);
                }
                in_model = Some(name.eq_ignore_ascii_case(b"*Model_Space") || legacy_model);
            }
            b"ENDBLK" if in_model.is_some() => in_model = None,
            b"BLOCK" | b"ENDBLK" => return Err(UseEzdxf),
            b"LINE" if in_model == Some(true) => out.extend(Line::parse(body)?.points),
            _ => {}
        }
        Ok(())
    })?;
    if in_model.is_some() {
        return Err(UseEzdxf);
    }
    Ok(())
}

/// Read WCS start/end pairs in ezdxf modelspace order, six f64 values per row.
pub fn read_lines(bytes: &[u8]) -> Result<Vec<f64>, UseEzdxf> {
    if bytes.starts_with(b"AutoCAD Binary DXF") {
        return Err(UseEzdxf);
    }
    let sections = Sections::scan(bytes)?;
    let version = sections.version()?;
    let r12 = version == b"AC1009";
    // Hybrid R12 files can place table or entity attributes in later subclasses.
    if r12 && sections.has_subclass_markers {
        return Err(UseEzdxf);
    }
    if !matches!(
        version,
        b"AC1009" | b"AC1021" | b"AC1024" | b"AC1027" | b"AC1032"
    ) {
        return Err(UseEzdxf);
    }
    let layouts = Layouts::from_tables(sections.tables.unwrap_or_default())?;
    let mut out = Vec::new();
    model_block_lines(sections.blocks.unwrap_or_default(), r12, &mut out)?;
    records(sections.entities.ok_or(UseEzdxf)?, |kind, body| {
        if kind == b"LINE" {
            let line = Line::parse(body)?;
            if layouts.is_model(&line)? {
                out.extend(line.points);
            }
        }
        Ok(())
    })?;
    Ok(out)
}
