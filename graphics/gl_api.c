#include "gl_api.h"
#include <stdint.h>
#include <stdio.h>
#include <string.h>

PxGL px_gl;
static bool gl41_compat;

#define PX_LOAD_REQ(field, type)                                                \
    do {                                                                        \
        SDL_FunctionPointer fn_ = SDL_GL_GetProcAddress("gl" #field);           \
        if (!fn_) {                                                             \
            fprintf(stderr, "Parallax | missing OpenGL proc gl%s\n", #field);   \
            return false;                                                       \
        }                                                                       \
        px_gl.field = (type)fn_;                                                \
    } while (0)

#define PX_LOAD_OPT(field, type)                                                \
    do {                                                                        \
        if (!force_gl41) {                                                      \
            SDL_FunctionPointer fn_ = SDL_GL_GetProcAddress("gl" #field);       \
            px_gl.field = fn_ ? (type)fn_ : NULL;                               \
        } else {                                                                \
            px_gl.field = NULL;                                                 \
        }                                                                       \
    } while (0)

bool px_gl_load(bool force_gl41) {
    memset(&px_gl, 0, sizeof(px_gl));

    PX_LOAD_REQ(ActiveTexture, PFNGLACTIVETEXTUREPROC);
    PX_LOAD_REQ(AttachShader, PFNGLATTACHSHADERPROC);
    PX_LOAD_REQ(BeginQuery, PFNGLBEGINQUERYPROC);
    PX_LOAD_REQ(BindBuffer, PFNGLBINDBUFFERPROC);
    PX_LOAD_REQ(BindFramebuffer, PFNGLBINDFRAMEBUFFERPROC);
    PX_LOAD_REQ(BindVertexArray, PFNGLBINDVERTEXARRAYPROC);
    PX_LOAD_REQ(BlendFuncSeparate, PFNGLBLENDFUNCSEPARATEPROC);
    PX_LOAD_REQ(BlendEquationSeparate, PFNGLBLENDEQUATIONSEPARATEPROC);
    PX_LOAD_REQ(DeleteBuffers, PFNGLDELETEBUFFERSPROC);
    PX_LOAD_REQ(DeleteVertexArrays, PFNGLDELETEVERTEXARRAYSPROC);
    PX_LOAD_REQ(DeleteFramebuffers, PFNGLDELETEFRAMEBUFFERSPROC);
    PX_LOAD_REQ(BufferData, PFNGLBUFFERDATAPROC);
    PX_LOAD_REQ(BufferSubData, PFNGLBUFFERSUBDATAPROC);
    PX_LOAD_REQ(CheckFramebufferStatus, PFNGLCHECKFRAMEBUFFERSTATUSPROC);
    PX_LOAD_REQ(CompileShader, PFNGLCOMPILESHADERPROC);
    PX_LOAD_REQ(CreateProgram, PFNGLCREATEPROGRAMPROC);
    PX_LOAD_REQ(CreateShader, PFNGLCREATESHADERPROC);
    PX_LOAD_REQ(DeleteProgram, PFNGLDELETEPROGRAMPROC);
    PX_LOAD_REQ(DeleteShader, PFNGLDELETESHADERPROC);
    PX_LOAD_REQ(DrawArraysInstanced, PFNGLDRAWARRAYSINSTANCEDPROC);
    PX_LOAD_REQ(DrawElementsInstanced, PFNGLDRAWELEMENTSINSTANCEDPROC);
    PX_LOAD_REQ(EnableVertexAttribArray, PFNGLENABLEVERTEXATTRIBARRAYPROC);
    PX_LOAD_REQ(DrawBuffers, PFNGLDRAWBUFFERSPROC);
    PX_LOAD_REQ(EndQuery, PFNGLENDQUERYPROC);
    PX_LOAD_REQ(FramebufferTexture2D, PFNGLFRAMEBUFFERTEXTURE2DPROC);
    PX_LOAD_REQ(FramebufferTextureLayer, PFNGLFRAMEBUFFERTEXTURELAYERPROC);
    PX_LOAD_REQ(BlitFramebuffer, PFNGLBLITFRAMEBUFFERPROC);
    PX_LOAD_REQ(GenBuffers, PFNGLGENBUFFERSPROC);
    PX_LOAD_REQ(GenerateMipmap, PFNGLGENERATEMIPMAPPROC);
    PX_LOAD_REQ(GenFramebuffers, PFNGLGENFRAMEBUFFERSPROC);
    PX_LOAD_REQ(GenQueries, PFNGLGENQUERIESPROC);
    PX_LOAD_REQ(GenVertexArrays, PFNGLGENVERTEXARRAYSPROC);
    PX_LOAD_REQ(GetProgramInfoLog, PFNGLGETPROGRAMINFOLOGPROC);
    PX_LOAD_REQ(GetProgramiv, PFNGLGETPROGRAMIVPROC);
    PX_LOAD_REQ(GetQueryObjectui64v, PFNGLGETQUERYOBJECTUI64VPROC);
    PX_LOAD_REQ(GetQueryObjectuiv, PFNGLGETQUERYOBJECTUIVPROC);
    PX_LOAD_REQ(GetShaderInfoLog, PFNGLGETSHADERINFOLOGPROC);
    PX_LOAD_REQ(GetShaderiv, PFNGLGETSHADERIVPROC);
    PX_LOAD_REQ(GetStringi, PFNGLGETSTRINGIPROC);
    PX_LOAD_REQ(GetUniformLocation, PFNGLGETUNIFORMLOCATIONPROC);
    PX_LOAD_REQ(LinkProgram, PFNGLLINKPROGRAMPROC);
    PX_LOAD_REQ(ShaderSource, PFNGLSHADERSOURCEPROC);
    PX_LOAD_REQ(TexImage3D, PFNGLTEXIMAGE3DPROC);
    PX_LOAD_REQ(TexSubImage3D, PFNGLTEXSUBIMAGE3DPROC);
    PX_LOAD_REQ(Uniform1f, PFNGLUNIFORM1FPROC);
    PX_LOAD_REQ(Uniform1i, PFNGLUNIFORM1IPROC);
    PX_LOAD_REQ(Uniform2f, PFNGLUNIFORM2FPROC);
    PX_LOAD_REQ(Uniform3f, PFNGLUNIFORM3FPROC);
    PX_LOAD_REQ(Uniform3fv, PFNGLUNIFORM3FVPROC);
    PX_LOAD_REQ(Uniform4fv, PFNGLUNIFORM4FVPROC);
    PX_LOAD_REQ(Uniform4uiv, PFNGLUNIFORM4UIVPROC);
    PX_LOAD_REQ(UniformMatrix3fv, PFNGLUNIFORMMATRIX3FVPROC);
    PX_LOAD_REQ(UniformMatrix4fv, PFNGLUNIFORMMATRIX4FVPROC);
    PX_LOAD_REQ(UseProgram, PFNGLUSEPROGRAMPROC);
    PX_LOAD_REQ(VertexAttrib4f, PFNGLVERTEXATTRIB4FPROC);
    PX_LOAD_REQ(VertexAttribDivisor, PFNGLVERTEXATTRIBDIVISORPROC);
    PX_LOAD_REQ(VertexAttribI4ui, PFNGLVERTEXATTRIBI4UIPROC);
    PX_LOAD_REQ(VertexAttribIPointer, PFNGLVERTEXATTRIBIPOINTERPROC);
    PX_LOAD_REQ(VertexAttribPointer, PFNGLVERTEXATTRIBPOINTERPROC);

    PX_LOAD_OPT(TexStorage2D, PFNGLTEXSTORAGE2DPROC);
    PX_LOAD_OPT(TexStorage3D, PFNGLTEXSTORAGE3DPROC);
    PX_LOAD_OPT(DrawArraysInstancedBaseInstance, PFNGLDRAWARRAYSINSTANCEDBASEINSTANCEPROC);

    gl41_compat = force_gl41 || !px_gl.TexStorage2D || !px_gl.TexStorage3D ||
                  !px_gl.DrawArraysInstancedBaseInstance;
    return true;
}

bool px_gl_is_gl41_compat(void) {
    return gl41_compat;
}

static void format_for_internal(GLenum internalformat, GLenum *format, GLenum *type) {
    switch (internalformat) {
    case GL_R32F:
        *format = GL_RED;
        *type = GL_FLOAT;
        break;
    case GL_RGBA16F:
        *format = GL_RGBA;
        *type = GL_HALF_FLOAT;
        break;
    case GL_DEPTH_COMPONENT24:
        *format = GL_DEPTH_COMPONENT;
        *type = GL_UNSIGNED_INT;
        break;
    case GL_SRGB8_ALPHA8:
    case GL_RGBA8:
    default:
        *format = GL_RGBA;
        *type = GL_UNSIGNED_BYTE;
        break;
    }
}

void px_tex_storage_2d(GLenum target, GLsizei levels, GLenum internalformat,
                       GLsizei width, GLsizei height) {
    if (px_gl.TexStorage2D) {
        px_gl.TexStorage2D(target, levels, internalformat, width, height);
        return;
    }
    GLenum format = GL_RGBA, type = GL_UNSIGNED_BYTE;
    format_for_internal(internalformat, &format, &type);
    GLsizei w = width > 1 ? width : 1;
    GLsizei h = height > 1 ? height : 1;
    for (GLsizei lv = 0; lv < levels; lv++) {
        glTexImage2D(target, lv, (GLint)internalformat, w, h, 0, format, type, NULL);
        if (w > 1) w >>= 1;
        if (h > 1) h >>= 1;
    }
    glTexParameteri(target, GL_TEXTURE_BASE_LEVEL, 0);
    glTexParameteri(target, GL_TEXTURE_MAX_LEVEL, levels > 0 ? levels - 1 : 0);
}

void px_tex_storage_3d(GLenum target, GLsizei levels, GLenum internalformat,
                       GLsizei width, GLsizei height, GLsizei depth) {
    if (px_gl.TexStorage3D) {
        px_gl.TexStorage3D(target, levels, internalformat, width, height, depth);
        return;
    }
    GLenum format = GL_RGBA, type = GL_UNSIGNED_BYTE;
    format_for_internal(internalformat, &format, &type);
    bool is_array = (target == GL_TEXTURE_2D_ARRAY);
    GLsizei w = width > 1 ? width : 1;
    GLsizei h = height > 1 ? height : 1;
    GLsizei d = depth > 1 ? depth : 1;
    for (GLsizei lv = 0; lv < levels; lv++) {
        glTexImage3D(target, lv, (GLint)internalformat, w, h, d, 0, format, type, NULL);
        if (w > 1) w >>= 1;
        if (h > 1) h >>= 1;
        if (!is_array && d > 1) d >>= 1;
    }
    glTexParameteri(target, GL_TEXTURE_BASE_LEVEL, 0);
    glTexParameteri(target, GL_TEXTURE_MAX_LEVEL, levels > 0 ? levels - 1 : 0);
}

void px_draw_instanced_tiles(GLsizei vertex_count, GLsizei instance_count,
                             GLuint base_instance, GLuint tile_vbo) {
    if (px_gl.DrawArraysInstancedBaseInstance) {
        px_gl.DrawArraysInstancedBaseInstance(GL_TRIANGLES, 0, vertex_count,
                                              instance_count, base_instance);
        return;
    }
    if (base_instance != 0) {
        glBindBuffer(GL_ARRAY_BUFFER, tile_vbo);
        glVertexAttribIPointer(0, 4, GL_INT, (GLsizei)(4 * sizeof(int)),
                               (const void *)(uintptr_t)((size_t)base_instance * 4u * sizeof(int)));
    }
    glDrawArraysInstanced(GL_TRIANGLES, 0, vertex_count, instance_count);
    if (base_instance != 0) {
        glVertexAttribIPointer(0, 4, GL_INT, (GLsizei)(4 * sizeof(int)), NULL);
    }
}
