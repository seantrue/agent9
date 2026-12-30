/* A fixed table of closure trampolines in the program text.
 * Each loads its own slot {closure, target} from py9_ffi_slots and enters the
 * target the way libffi's static trampolines do: closure at [sp, #8] after
 * the stack is dropped by 16 (ffi_closure_SYSV_alt in libffi's sysv.S undoes it;
 * on amd64, ffi_closure_unix64_alt in unix64.S). Each is 32 bytes on both
 * architectures; py9_ffi_closure.c counts on that. */
#define PY9_FFI_NTRAMP 4096
#if defined(__x86_64__)
	.text
	.balign 32
	.globl py9_ffi_tramps
	.type py9_ffi_tramps, @function
py9_ffi_tramps:
	.set i, 0
	.rept PY9_FFI_NTRAMP
	subq	$16, %rsp
	movq	%r10, (%rsp)
	movq	py9_ffi_slots + i*16(%rip), %r10	/* the closure */
	movq	%r10, 8(%rsp)
	movq	py9_ffi_slots + i*16 + 8(%rip), %r10	/* the function to enter */
	jmp	*%r10
	.balign 32
	.set i, i+1
	.endr
	.size py9_ffi_tramps, . - py9_ffi_tramps
#else
	.text
	.align 4
	.globl py9_ffi_tramps
	.type py9_ffi_tramps, %function
py9_ffi_tramps:
	.set i, 0
	.rept PY9_FFI_NTRAMP
	adrp	x16, py9_ffi_slots + i*16
	add	x16, x16, :lo12:py9_ffi_slots + i*16
	ldp	x17, x16, [x16]
	sub	sp, sp, #16
	str	x17, [sp, #8]
	br	x16
	nop
	nop
	.set i, i+1
	.endr
	.size py9_ffi_tramps, . - py9_ffi_tramps
#endif
