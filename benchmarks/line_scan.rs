//! Timing probe for ASCII DXF. The caller checks its entire output against ezdxf.
//! Reads ENTITIES only, uses flag 67 for paperspace, and does not expand INSERTs.
use std::{
    env,
    error::Error,
    fs,
    io::{self, Write},
    str,
};

#[derive(Default)]
struct Line {
    coords: [Option<f64>; 6],
    paperspace: bool,
    app_depth: usize,
}

impl Line {
    fn tag(&mut self, code: &[u8], value: &[u8]) -> Result<(), Box<dyn Error>> {
        if code == b"102" {
            if value.starts_with(b"{") {
                self.app_depth += 1;
            } else if value.ends_with(b"}") {
                self.app_depth = self.app_depth.checked_sub(1).ok_or("unbalanced app data")?;
            }
            return Ok(());
        }
        if self.app_depth > 0 {
            return Ok(());
        }
        let index = match code {
            b"10" => 0,
            b"20" => 1,
            b"30" => 2,
            b"11" => 3,
            b"21" => 4,
            b"31" => 5,
            b"67" => {
                self.paperspace = str::from_utf8(value.trim_ascii())?.parse::<i16>()? != 0;
                return Ok(());
            }
            _ => return Ok(()),
        };
        self.coords[index] = Some(str::from_utf8(value.trim_ascii())?.parse()?);
        Ok(())
    }

    fn emit(self, out: &mut impl Write) -> Result<(), Box<dyn Error>> {
        if self.app_depth > 0 {
            return Err("unclosed app data".into());
        }
        if !self.paperspace {
            for (index, coord) in self.coords.into_iter().enumerate() {
                let v = match index {
                    2 | 5 => coord.unwrap_or(0.0),
                    _ => coord.ok_or("missing LINE x/y coordinate")?,
                };
                out.write_all(&v.to_le_bytes())?;
            }
        }
        Ok(())
    }
}

fn main() -> Result<(), Box<dyn Error>> {
    let path = env::args_os().nth(1).ok_or("expected an ASCII DXF path")?;
    let bytes = fs::read(path)?;
    let mut rows = bytes.split(|&c| c == b'\n');
    let mut out = io::BufWriter::new(io::stdout().lock());
    let mut in_entities = false;
    let mut line: Option<Line> = None;
    while let Some(code) = rows.next() {
        let value = rows.next().ok_or("incomplete tag or missing ENTITIES")?;
        let value = value.strip_suffix(b"\r").unwrap_or(value);
        let code = code.trim_ascii();
        if code == b"0" {
            if let Some(previous) = line.take() {
                previous.emit(&mut out)?;
            }
            match value {
                b"SECTION" => {
                    let code = rows.next().ok_or("missing section name code")?;
                    let name = rows.next().ok_or("missing section name")?;
                    if code.trim_ascii() != b"2" {
                        return Err("expected section name code 2".into());
                    }
                    in_entities = name.trim_ascii_end() == b"ENTITIES";
                }
                b"ENDSEC" if in_entities => {
                    out.flush()?;
                    return Ok(());
                }
                b"LINE" if in_entities => line = Some(Line::default()),
                _ => {}
            }
        } else if let Some(current) = line.as_mut() {
            current.tag(code, value)?;
        }
    }
    Err("incomplete or missing ENTITIES section".into())
}
