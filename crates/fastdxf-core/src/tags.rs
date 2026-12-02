use crate::UseEzdxf;
use memchr::memchr;

#[derive(Clone, Copy)]
pub(crate) struct Tag<'a> {
    pub code: i32,
    pub value: &'a [u8],
    pub start: usize,
    pub value_start: usize,
}

pub(crate) struct Tags<'a> {
    bytes: &'a [u8],
    pub pos: usize,
}

impl<'a> Tags<'a> {
    pub fn new(bytes: &'a [u8]) -> Self {
        Self { bytes, pos: 0 }
    }

    fn row(&mut self) -> Result<&'a [u8], UseEzdxf> {
        let rest = &self.bytes[self.pos..];
        if rest.is_empty() {
            return Err(UseEzdxf);
        }
        let end = memchr(b'\n', rest).unwrap_or(rest.len());
        self.pos += end + usize::from(end < rest.len());
        Ok(rest[..end].strip_suffix(b"\r").unwrap_or(&rest[..end]))
    }

    pub fn next(&mut self) -> Result<Option<Tag<'a>>, UseEzdxf> {
        while self.pos < self.bytes.len() {
            let start = self.pos;
            let code = number(self.row()?)?;
            let value_start = self.pos;
            let value = self.row()?;
            if code != 999 {
                return Ok(Some(Tag {
                    code,
                    value,
                    start,
                    value_start,
                }));
            }
        }
        Ok(None)
    }
}

pub(crate) fn number<T: std::str::FromStr>(value: &[u8]) -> Result<T, UseEzdxf> {
    std::str::from_utf8(value.trim_ascii())
        .map_err(|_| UseEzdxf)?
        .parse()
        .map_err(|_| UseEzdxf)
}

/// Visit records without building per-record tag lists. Only consumers of a
/// particular type need to interpret its fields.
pub(crate) fn records<'a>(
    section: &'a [u8],
    mut visit: impl FnMut(&[u8], &'a [u8]) -> Result<(), UseEzdxf>,
) -> Result<(), UseEzdxf> {
    let mut tags = Tags::new(section);
    let mut current = None;
    while let Some(tag) = tags.next()? {
        if tag.code == 0 {
            if let Some((kind, start)) = current {
                visit(kind, &section[start..tag.start])?;
            }
            current = Some((tag.value.trim_ascii(), tags.pos));
        } else if current.is_none() {
            return Err(UseEzdxf);
        }
    }
    if let Some((kind, start)) = current {
        visit(kind, &section[start..])?;
    }
    Ok(())
}

/// Skip the contents of application groups, XDATA and embedded objects.
pub(crate) fn fields<'a>(
    body: &'a [u8],
    mut visit: impl FnMut(Tag<'a>) -> Result<(), UseEzdxf>,
) -> Result<(), UseEzdxf> {
    let mut tags = Tags::new(body);
    while let Some(tag) = tags.next()? {
        match tag.code {
            102 if tag.value.starts_with(b"{") => {
                // ezdxf groups point components before interpreting application data.
                visit(tag)?;
                let app = &tag.value[1..];
                loop {
                    let inner = tags.next()?.ok_or(UseEzdxf)?;
                    if inner.code == 102 {
                        if inner.value == b"}" || inner.value.strip_suffix(b"}") == Some(app) {
                            break;
                        }
                        return Err(UseEzdxf);
                    }
                }
            }
            1001 => break,
            101 if tag.value == b"Embedded Object" => break,
            _ => visit(tag)?,
        }
    }
    Ok(())
}
