" Normalize CSV on save with csvkit's csvformat.
" -S / --skipinitialspace strips spaces immediately after the delimiter.
function! s:CsvFormatOnSave() abort
  if !executable('csvformat')
    return
  endif
  let l:view = winsaveview()
  let l:original = getline(1, '$')
  silent! %!csvformat -S
  if v:shell_error
    " A failed filter empties the buffer, so restore the original text.
    call setline(1, l:original)
    if line('$') > len(l:original)
      silent! execute (len(l:original) + 1) . ',$delete _'
    endif
  else
    call winrestview(l:view)
  endif
endfunction

augroup csv_format_on_save
  autocmd! * <buffer>
  autocmd BufWritePre <buffer> call <SID>CsvFormatOnSave()
augroup END
